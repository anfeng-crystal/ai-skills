import com.google.gson.*;
import java.io.*;
import java.lang.reflect.*;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.net.SocketPermission;
import java.util.*;
import java.util.regex.*;
import kd.bos.entity.MainEntityType;
import kd.bos.entity.datamodel.*;
import kd.bos.entity.formula.*;
import kd.bos.entity.function.*;
import kd.bos.entity.property.*;
import kd.bos.entity.rule.*;
import kd.bos.form.IFormView;
import kd.bos.form.IClientViewProxy;
import kd.bos.form.rule.FormRuleExecuteContext;
import kd.bos.form.rule.ClientRuleExecuteContext;
import kd.bos.dataentity.entity.DynamicObject;
import kd.bos.metadata.entity.rule.BizRule;
import kd.bos.metadata.entity.rule.BizRuleAction;
import kd.bos.metadata.form.*;
import kd.bos.metadata.form.rule.*;
import kd.bos.metadata.form.control.FieldAp;
import kd.bos.metadata.form.control.ButtonAp;

/** One synthetic head row per request. Only whitelisted SDK rule actions reach the model. */
public final class NativeRules {
    static final Gson JSON=new GsonBuilder().serializeNulls().disableHtmlEscaping().create();
    static final String ROOT="offlinehead";
    static final Pattern IDENT=Pattern.compile("[A-Za-z_][A-Za-z0-9_]{0,79}");
    static final Pattern ASSIGN=Pattern.compile("^\\s*([A-Za-z_][A-Za-z0-9_]*)\\s*=\\s*(.+)$");
    static final Pattern FN=Pattern.compile("([A-Za-z_][A-Za-z0-9_]*)\\s*\\(");
    static final Set<String> FUNCTIONS=Set.of("IF","ABS","ROUND","MAX","MIN","LEN","LOWER","UPPER","TRIM","AND","OR","NOT","ISNULL","CONCATENATE");
    static final Set<String> EVENTS=Set.of("ItemAdded","Initialized","FieldChanged");
    static final int MAX=262144;
    static final class Pending extends RuntimeException {Pending(String message){super(message);}}
    static void require(boolean ok,String why){if(!ok)throw new Pending(why);}
    static String str(JsonObject o,String k,String fallback){return o.has(k)&&!o.get(k).isJsonNull()?o.get(k).getAsString():fallback;}
    static JsonObject props(JsonObject o){return o.has("props")?o.getAsJsonObject("props"):o;}
    static JsonArray array(JsonObject o,String k){return o.has(k)?o.getAsJsonArray(k):new JsonArray();}
    static int integer(JsonObject o,String k,int def){String v=str(o,k,"");return v.isEmpty()?def:Integer.parseInt(v);}
    static String ident(String s){require(IDENT.matcher(s).matches(),"invalid-identifier");return s;}
    static String id(JsonObject o,String fallback){
        String s=str(o,"id",fallback);if(s.isBlank())return fallback;
        require(s.matches("[A-Za-z0-9_+./=$-]{1,120}"),"invalid-id");return s;
    }
    static Object scalar(JsonElement e){
        if(e.isJsonNull())return null;
        require(e.isJsonPrimitive(),"scalar-required");
        var v=e.getAsJsonPrimitive();
        if(v.isBoolean())return v.getAsBoolean();
        if(v.isNumber()){
            BigDecimal d=v.getAsBigDecimal();
            require(d.precision()<=38 && Math.abs((long)d.scale())<=28,"number-out-of-bounds");return d;
        }
        require(v.getAsString().length()<=4096,"text-too-long");return v.getAsString();
    }
    static Map<String,Object> obj(Object... fields){
        Map<String,Object> m=new LinkedHashMap<>();
        for(int i=0;i<fields.length;i+=2)m.put((String)fields[i],fields[i+1]);return m;
    }
    @SuppressWarnings({"unchecked","removal"})
    static void isolate() throws ReflectiveOperationException{
        var sm=System.getSecurityManager();
        if(sm==null)throw new IllegalStateException("sandbox required");
        for(Permission p:List.of(new SocketPermission("localhost:1","connect"),new FilePermission("blocked","write"),new FilePermission("blocked","execute"))){
            try{sm.checkPermission(p);throw new IllegalStateException("unsafe policy");}catch(SecurityException expected){}
        }
        // Supply an empty business-extension catalog in this disposable VM. No plugin, tenant, or DB lookup.
        Field f=FunctionTypes.class.getDeclaredField("allBillFunctionTypes");
        f.setAccessible(true);f.set(null,new FunctionTypes());
        // RuleContainer consults printrulelog on every dispatch. This standalone model has no bill parameters.
        Field services=kd.bos.service.ServiceSvcFactory.class.getDeclaredField("serviceInstanceMap");
        services.setAccessible(true);
        ((Map)services.get(null)).put("IParameterReaderService",proxy(kd.bos.param.service.IParameterReaderService.class,(o,m,a)->{
            require(m.getName().equals("getBillParameter") && ROOT.equals(a[0]),"parameter-service-required");
            return null;
        }));
    }
    final Map<String,Object> vals=new LinkedHashMap<>(),commands=new LinkedHashMap<>();
    final List<Object> effects=new ArrayList<>(), trace=new ArrayList<>(),clients=new ArrayList<>();
    final List<String> pending=new ArrayList<>();
    final Map<String,Map<String,Object>> effectsById=new HashMap<>();
    final Map<String,ControlAp<?>> controls=new LinkedHashMap<>();
    final FormMetadata form=new FormMetadata(){@Override public ControlAp<?> getItem(String key){return controls.get(key);}};
    final MainEntityType meta=new MainEntityType();
    final DynamicObject row;
    final TreeReference tree;
    final ReferenceInputs references;
    final IDataModel model;
    final IFormView view;
    final RaiseEventType event;
    final String field;
    final List<Map<String,Object>> writes=new ArrayList<>();
    int generated=0;
    NativeRules(JsonObject request){
        String ev=str(request,"event","FieldChanged");require(EVENTS.contains(ev),"unsupported-event");
        event=RaiseEventType.valueOf(ev);field=str(request,"field","");
        JsonObject input=request.getAsJsonObject("values");
        require(input!=null&&input.size()<=512,"values-required");
        meta.beginInit();meta.setName(ROOT);
        tree=request.has("parent")?new TreeReference(meta,request.get("parent")):null;
        references=new ReferenceInputs(meta,request,input,tree!=null);
        for(var e:input.entrySet()){
            String key=ident(e.getKey());Object v=scalar(e.getValue());vals.put(key,v);
            if(references.has(key))continue;
            if(tree!=null&&key.equalsIgnoreCase("parent")){
                require(key.equals("parent"),"invalid-parent-alias");
                require(v==null,"parent-in-values-must-be-null");continue;
            }
            if(tree!=null&&TreeReference.FIELDS.contains(key)){TreeReference.register(meta,key);continue;}
            FieldProp p=v instanceof BigDecimal?new DecimalProp():v instanceof Boolean?new BooleanProp():new TextProp();
            p.setName(key);meta.addProperty(p);
        }
        require(field.isEmpty()||knownField(field),"unknown-changed-field");
        meta.endInit();row=new DynamicObject(meta);
        vals.forEach((k,v)->{if(tree==null||!k.equals("parent"))row.set(k,references.has(k)?references.get(k):modelValue(k,v));});
        if(tree!=null)row.set("parent",tree.selected);
        var root=new FormAp();root.setId(ROOT);root.setKey(ROOT);controls.put(ROOT,root);
        model=proxy(IDataModel.class,(o,m,a)->switch(m.getName()){
            case "getDataEntityType"->meta;
            case "getDataEntity"->row;
            case "getProperty"->meta.getProperty((String)a[0]);
            case "getValue"->tree!=null&&"parent".equals(a[0])?tree.selected:references.has((String)a[0])?references.get((String)a[0]):vals.get((String)a[0]);
            case "setValue"->{
                String k=(String)a[0];require(writable(k)||references.has(k)&&a[1]==null,"unknown-write-target");
                Object val=a[1];require(val==null||val instanceof String||val instanceof Boolean||val instanceof Number,"non-scalar-result");
                if(val instanceof String s)require(s.length()<=8192,"text-too-long");
                row.set(k,modelValue(k,val));if(references.has(k))references.clear(k);vals.put(k,val);writes.add(obj("key",k,"value",val));yield null;
            }
            case "toString"->ROOT;
            default->throw new Pending("model-service-required");
        });
        var sink=proxy(IClientViewProxy.class,(o,m,a)->{
            require(m.getName().equals("addRuleAction"),"client-service-required");
            var effect=effectsById.get((String)a[0]);require(effect!=null,"unknown-client-action");
            var entry=new LinkedHashMap<>(effect);entry.put("command",commands.get(a[0]));effects.add(entry);return null;
        });
        var show=new kd.bos.form.FormShowParameter();
        view=proxy(IFormView.class,(o,m,a)->switch(m.getName()){
            case "getService"->a[0]==IDataModel.class?model:a[0]==IClientViewProxy.class?sink:null;
            case "getModel"->model;
            case "getFormShowParameter"->show;
            case "getControl"->null;
            case "getEntityId","getFormId","getPageId","toString"->ROOT;
            default->throw new Pending("view-service-required");
        });
    }
    static <T>T proxy(Class<T> type,InvocationHandler handler){
        return type.cast(Proxy.newProxyInstance(NativeRules.class.getClassLoader(),new Class<?>[]{type},handler));
    }
    boolean knownField(String key){return vals.containsKey(key)||tree!=null&&key.equals("parent");}
    boolean writable(String key){return vals.containsKey(key)&&!references.has(key)&&(tree==null||!key.equals("parent"));}
    Object modelValue(String key,Object value){
        return tree!=null&&TreeReference.FIELDS.contains(key)?TreeReference.typed(key,value):value;
    }
    String expression(String text){
        String s=text.trim();
        require(s.length()<=512&&!s.contains("\\")&&!s.contains("\n"),"unsupported-expression");
        String body=s.replaceAll("\"[^\"]*\"","").replaceAll("'[^']*'","");
        require(body.matches("[A-Za-z0-9_ ()+*/.,=<>&!%\\t-]*"),"unsupported-expression");
        String scalarBody=tree==null?body:TreeReference.PATH.matcher(body).replaceAll("treefield");
        if(references.present())scalarBody=references.checkedBody(scalarBody);
        require(!Pattern.compile("(?<![0-9])[.]|[.](?![0-9])").matcher(scalarBody).find(),"non-scalar-path");
        require(!body.contains("/*")&&!body.contains("//")&&!body.contains("--"),"unsupported-expression");
        int depth=0;
        for(char ch:body.toCharArray()){if(ch=='(')depth++;if(ch==')')depth--;require(depth>=0&&depth<=24,"expression-depth");}
        require(depth==0,"unbalanced-expression");
        Matcher fn=FN.matcher(body);while(fn.find())require(FUNCTIONS.contains(fn.group(1).toUpperCase(Locale.ROOT)),"external-function");
        if(!s.isEmpty())for(String name:kd.bos.formula.FormulaEngine.extractVariables(s)){
            require(writable(name)||references.approved(name)||tree!=null&&TreeReference.approved(name),"unknown-expression-field");
        }
        return s;
    }
    Object eval(String expr){
        var p=new ExpressionParameter(expression(expr),new RowDataModel(ROOT,model),new FunctionManage());
        p.setActiveRow(row);p.setRowIndex(0);
        Object result=CalcExprParser.getExpressionValue(p);
        require(result==null||result instanceof String||result instanceof Boolean||result instanceof Number,"non-scalar-result");
        return result;
    }
    static FormRuleAction control(String tag){
        return switch(tag){
            case "HideFieldAction"->new HideFieldAction(); case "ShowFieldAction"->new ShowFieldAction();
            case "HideControlAction"->new HideControlAction(); case "ShowControlAction"->new ShowControlAction();
            case "LockFieldAction"->new LockFieldAction(); case "UnlockFieldAction"->new UnlockFieldAction();
            case "LockControlAction"->new LockControlAction(); case "UnlockControlAction"->new UnlockControlAction();
            case "ClientHideFieldAction"->new ClientHideFieldAction(); case "ClientShowFieldAction"->new ClientShowFieldAction();
            case "ClientHideControlAction"->new ClientHideControlAction(); case "ClientShowControlAction"->new ClientShowControlAction();
            case "ClientLockFieldAction"->new ClientLockFieldAction(); case "ClientUnlockFieldAction"->new ClientUnlockFieldAction();
            case "ClientLockControlAction"->new ClientLockControlAction(); case "ClientUnlockControlAction"->new ClientUnlockControlAction();
            default->throw new Pending("unsupported-action");
        };
    }
    BizRuleAction action(JsonObject a,String kind,PackActions pack){
        JsonObject p=props(a);
        String tag=ident(str(a,"tag",str(p,"ActionType",""))),uid=id(a,"a"+(++generated));
        require(!effectsById.containsKey(uid),"duplicate-action-id");
        BizRuleAction act;
        if(kind.equals("BizRule")){
            if(tag.equals("SetEqutionAction")||tag.equals("TakeBasePropertyAction")){
                boolean take=tag.equals("TakeBasePropertyAction");
                act=pack.mapping(p,take);
                String type=ident(str(p,"ActionType",tag));
                require(type.equals(tag)||take&&type.equals("TakeBaseProAction"),"invalid-mapping-type");tag=type;
            }else if(tag.equals("FormulaAction")){
                String exp=str(p,"Expression","").trim();
                var m=ASSIGN.matcher(exp);
                require(m.matches()&&writable(m.group(1)),"invalid-formula-target");
                if(!pack.timeFormula(m.group(2)))expression(m.group(2));
                var f=new kd.bos.metadata.entity.rule.FormulaAction();f.setExpression(exp);act=f;
            }else if(tag.equals("ClearValueAction")){
                String exp=str(p,"Expression","").trim();
                require(exp.length()<=512,"clear-too-long");
                for(String key:exp.split(":",-1))pack.clearTarget(ident(key));
                var f=new kd.bos.metadata.entity.rule.ClearValueAction();f.setExpression(exp);act=f;
            }else throw new Pending("unsupported-business-action");
        }else{
            boolean client=kind.equals("ClientRule");
            require(tag.startsWith("Client")==client,"action-scope");
            FormRuleAction f=control(tag);List<FieldId> targets=new ArrayList<>();List<String> keys=new ArrayList<>();
            JsonArray arr=array(a,"fields");require(arr.size()>0&&arr.size()<=128,"targets-required");
            for(JsonElement e:arr){
                String key=ident(e.getAsString());keys.add(key);targets.add(new FieldId(key));
                if(tag.contains("Field"))require(vals.containsKey(key),"unknown-field-target");
                var node=tag.contains("Field")?(ControlAp<?>)new FieldAp():new ButtonAp();
                node.setKey(key);node.setId(key);node.setParentId(ROOT);controls.put(key,node);
            }
            if(f instanceof ClientSetPropAction cf)cf.setFieldIds(targets);else f.setFields(targets);
            boolean visibility=tag.contains("Show")||tag.contains("Hide");
            require(!effectsById.containsKey(uid),"duplicate-action-id");
            effectsById.put(uid,obj("tag",tag,"fields",keys,"property",visibility?"visible":"enabled",
                                      "value",tag.contains("Show")||tag.contains("Unlock"),"actionId",uid));
            act=f;
        }
        int ret=integer(p,"RET",kind.equals("BizRule")?253:251);
        require(ret>=0&&ret<=255,"invalid-ret");
        act.setRET(ret);act.setId(uid);act.setActionType(tag);act.setSeq(integer(p,"Seq",0));return act;
    }
    void rule(JsonObject r,String rid){
        JsonObject p=props(r);String kind=str(r,"tag","BizRule");
        commands.clear();effectsById.clear();
        var log=obj("id",rid,"tag",kind,"event",event.name());trace.add(log);
        if("false".equalsIgnoreCase(str(p,"Enabled","true"))||"0".equals(str(p,"Enabled","true"))){log.put("status","disabled");return;}
        BizRule desc=switch(kind){case "BizRule"->new BizRule();case "FormRule"->new FormRule();case "ClientRule"->new ClientRule();default->throw new Pending("unsupported-rule");};
        desc.setId(rid);desc.setEnabled(true);desc.setSeq(integer(p,"Seq",0));
        desc.setPreCondition(expression(str(p,"PreCondition","")));
        String trigger=str(p,"TriggerField","").trim();
        if(!trigger.isEmpty()){
            if(IDENT.matcher(trigger).matches())trigger="("+trigger+")";
            require(trigger.length()<=1024,"invalid-trigger");
            Matcher match=Pattern.compile("[(]([^()]*)[)]").matcher(trigger);
            int n=0;
            while(match.find()){require(knownField(ident(match.group(1))),"unknown-trigger-field");n++;}
            require(n>0&&n<=64,"invalid-trigger");
            desc.setTriggerField(trigger);
        }
        PackActions pack=new PackActions(this,r,log);
        for(String side:List.of("trueActions","falseActions")){
            JsonArray nodes=array(r,side);require(nodes.size()<=64,"too-many-actions");
            var dest=side.equals("trueActions")?desc.getTrueActions():desc.getFalseActions();
            for(JsonElement a:nodes)dest.add(action(a.getAsJsonObject(),kind,pack));
        }
        if(desc instanceof FormRule f)f.buildClientActions(form,commands);
        BR b=desc.buildEntityRule(ROOT);
        // AbstractRule.getId() provisions a service ID when the compiled rule has none. Always supply our local ID before SDK property copying.
        b.setId(rid);
        require(desc.getErrorInfos().isEmpty(),"metadata-error");
        for(var branch:List.of(b.getTrueActions(),b.getFalseActions()))for(var a:branch){
            if(a.get("dependencyFields") instanceof Set<?> set)a.put("dependencyFields",new ArrayList<>(set));
        }
        if(desc instanceof ClientRule){
            var payload=new ArrayList<Map<String,Object>>();
            b.execute(new ClientRuleExecuteContext(model,desc.getPreCondition(),payload));
            clients.add(obj("id",rid,"payload",payload,"trueActions",b.getTrueActions(),"falseActions",b.getFalseActions()));
            log.put("status","client-payload");return;
        }
        pack.inspect(b);
        log.put("dependencies",b.getDepFldKeys());
        if(event==RaiseEventType.FieldChanged&&!field.isEmpty()){
            Set<String> deps=b.getDepFldSet();
            if(deps==null||!deps.contains(field)){
                log.put("status","unrelated-field");return;
            }
        }
        var rows=List.of(new RowDataEntity(0,row));
        var tasks=RuleUtils.mapingRulesDataEntites(model,event,new ArrayList<>(List.of(b)),meta,rows);
        if(tasks.isEmpty()){log.put("status","event-skipped");return;}
        Object condition=eval(desc.getPreCondition());require(condition==null||condition instanceof Boolean,"nonboolean-condition");
        log.put("condition",Boolean.TRUE.equals(condition));int start=writes.size(),effectsStart=effects.size();
        if(!pack.dispatchable(b,Boolean.TRUE.equals(condition),event))return;
        for(var task:tasks)require(Objects.equals(task.Rule.getPreCondition(),b.getPreCondition()),"incomplete-rule-copy");
        var container=new kd.bos.mvc.form.FormRuleContainer(view){
            @Override protected Map<String,List<AbstractRule>> getAllEntityRules(){return Map.of(ROOT,List.of(b));}
        };
        var context=new FormRuleExecuteContext(view){
            boolean read;
            @Override public List<RowDataEntity> getDataEntities(){
                var data=super.getDataEntities();
                if(data!=null&&!data.isEmpty())read=true;
                return data;
            }
        };
        switch(event){
            case ItemAdded -> container.raiseItemAdded(meta,rows,context);
            case Initialized -> container.raiseInitialized(meta,rows,context);
            case FieldChanged -> {
                String key=field;
                if(key.isEmpty()){
                    Set<String> deps=b.getDepFldSet();
                    require(deps!=null&&deps.size()==1,"changed-field-required");
                    key=deps.iterator().next();
                }
                require(knownField(key),"unknown-changed-field");
                container.raiseDataChanged(meta.getProperty(key),rows,context);
            }
        }
        if(!context.read){log.put("status","event-skipped");return;}
        log.put("status","executed");log.put("writes",new ArrayList<>(writes.subList(start,writes.size())));
        log.put("effects",effects.size()-effectsStart);
    }
    Map<String,Object> execute(JsonObject request){
        var out=obj("ok",true,"values",vals,"trace",trace,"effects",effects,"clientRules",clients,"unsupported",pending);
        if(request.has("id"))out.put("id",scalar(request.get("id")));
        if(request.has("expression"))out.put("result",eval(request.get("expression").getAsString()));
        JsonArray raw=array(request,"rules");require(raw.size()<=128,"too-many-rules");
        List<JsonObject> rules=new ArrayList<>();for(JsonElement n:raw)rules.add(n.getAsJsonObject());
        rules.sort(Comparator.<JsonObject>comparingInt(n->integer(props(n),"Seq",0)).thenComparingInt(n->"BizRule".equals(str(n,"tag","BizRule"))?0:1));
        int index=0;
        for(var rule:rules){
            var rid=id(rule,"r"+(++index));
            try{rule(rule,rid);}
            catch(Pending ex){pending.add(rid+":"+ex.getMessage());lastError();}
            catch(Exception|LinkageError ex){pending.add(rid+":"+ex.getClass().getSimpleName());lastError();}
        }
        if(!references.cleared().isEmpty())out.put("clearedReferences",references.cleared());
        out.put("ok",pending.isEmpty());return out;
    }
    @SuppressWarnings("unchecked") void lastError(){if(!trace.isEmpty())((Map<String,Object>)trace.getLast()).put("status","unsupported");}
    static String run(String line){
        try{
            require(line.length()<=MAX,"request-too-large");
            JsonObject req=JsonParser.parseString(line).getAsJsonObject();
            return JSON.toJson(new NativeRules(req).execute(req));
        }catch(Exception|LinkageError|StackOverflowError e){
            return JSON.toJson(obj("ok",false,"unsupported",List.of(e instanceof Pending?e.getMessage():e.getClass().getSimpleName()),"trace",List.of(),"effects",List.of(),"values",Map.of()));
        }
    }
    public static void main(String[]args)throws Exception{
        PrintStream protocol=System.out;
        System.setOut(new PrintStream(OutputStream.nullOutputStream()));
        isolate();
        try(var in=new BufferedReader(new InputStreamReader(System.in,StandardCharsets.UTF_8))){
            String line;while((line=in.readLine())!=null){String result=run(line);protocol.println(result);protocol.flush();}
        }
    }
}
