import com.google.gson.*;
import java.io.*;
import java.lang.reflect.Method;
import java.math.BigDecimal;
import java.net.SocketPermission;
import java.nio.charset.StandardCharsets;
import java.security.Permission;
import java.util.*;
import java.util.regex.*;
import kd.bos.dataentity.entity.LocaleString;
import kd.bos.metadata.AbstractElement;
import kd.bos.metadata.entity.businessfield.BasedataField;
import kd.bos.metadata.entity.businessfield.MulBasedataField;
import kd.bos.metadata.list.ListOperationColumnAp;
import kd.bos.form.operatecol.OperationColItem;
import kd.bos.metadata.entity.*;
import kd.bos.metadata.entity.commonfield.DropdownItem;
import kd.bos.metadata.entity.commonfield.Field;
import kd.bos.metadata.form.*;
import kd.bos.metadata.form.container.TabPageAp;
import kd.bos.metadata.form.control.*;
import kd.bos.metadata.report.ReportEntity;
import kd.bos.metadata.report.ReportFormAp;

/** A single, resolved form tree, with no external plugins, account, stored metadata, or live operations. */
public final class NativePreview {
    static final Gson JSON=new GsonBuilder().serializeNulls().disableHtmlEscaping().create();
    static final int MAX_LINE=2_000_000, MAX_NODES=3000, MAX_DEPTH=64;
    static final Set<String> KEYS=Set.of((
        "AlignContent AlignItems AlignSelf BackColor CanFull CanSlide Clickable Collapsible DefaultView Direction FieldFontSize "+
        "FieldForeColor FollowTheme FontSize ForeColor GridCols GridRowHeight Grow Height Hidden HomeTab JustifyContent LabelDirection "+
        "LabelStyle LayoutStyle ListboxDiraction Lock LockStyle MobFieldPattern MobShowLines OperationStyle Order Overflow PageType "+
        "PaginationHide Radius RowHeight SeqColumnType ShowTitle ShowType Shrink SplitPosition SplitStyle TextAlign Top Visible Width "+
        "Wrap ZIndex fontClass Invisible FontWeight DefaultCollapse HideTitle Maximize LazyLoad LabelWidth FieldBackColor FieldTextAlign "+
        "AttachmentFileSource Background BusyTip ColumnOrderAndFilter CommitValidate Custom DataControl DefValue DragSort "+
        "F7ListFormId FieldName FieldType FireUpdEvt GridLayout Hyperlink IntervalTime IsSwitch Language ListFormId ListUserOption "+
        "MaxAtmSize Multi MustInput NewFilter OperationKey Position QueryType QuickAddNew SortField SortType SubTitle TargetIndex Type "+
        "EmptyText LableHyperlink MasterIdType MaxLength MinLength ShowStyle ShowUsed Template TimeZoneTransType ListFieldId EntityId "+
        "ButtonStyle AllowDoubleClick IsTheme IsMerge Uploadable ShowCount ReadOnly DateFormat LockedEmptyTip Suffix Password ShowEye "+
        "Placeholder MultiSelect Required HideHeader AllowFilter ToolTip ColumnWidth Precision Scale RowCount DisplayFormat Caption "+
        "HeadHeight AutoWrap Opacity MinHeight MaxHeight MinWidth MaxWidth FullLine FieldStyle TableHeaderCellBackColor "+
        "ZeroShow EnableNull BaseEntityId RefLayout ViewDetail DisplayStyle ComboValueCheck ColumnFilter ColumnOrder DataType RegionType "+
        "ShowSeq AutoRowHeight ColumnWidthStyle ShowSelChexkbox SplitPage ContainerType ListOpenLayoutBill EditSearchProp GL "+
        "CanUpload canUpload TabStyle Length OperationColumnShowStyle Split MultiLine FoldingState SelectedItemStyle BasedataEditStyle "+
        "DisplayProp ShowFrequent AllowAutoList OpenFuzzyQuery").split(" "));
    static final Set<String> ACTION_KEYS=Set.of("operationkey","operationname","permissionid","visible","locked","icon","fontsize","forecolor","showstyle");
    static final Pattern TOKEN=Pattern.compile("[A-Za-z0-9_+./=$:@-]{1,150}");
    static final Pattern UNSAFE=Pattern.compile("(?i)(javascript:|data:|https?://|file:|[<>\\\\\\x00-\\x1f])");
    static final Set<String> META=Set.of("Id","Key","Name","Title","ParentId","Index","PkId","FieldId","EntryId","Style","_Type_");
    static final class Invalid extends RuntimeException{Invalid(String reason){super(reason);}}
    static void require(boolean b,String msg){if(!b)throw new Invalid(msg);}
    static String token(String s){require(TOKEN.matcher(s).matches(),"invalid-identifier");return s;}
    static String safe(String s){require(s.length()<=1024&&!UNSAFE.matcher(s).find(),"invalid-text");return s;}
    static String get(JsonObject o,String k,String d){
        JsonElement e=o.get(k);
        if(e==null||e.isJsonNull())return d;
        require(e.isJsonPrimitive(),"scalar-required");
        return safe(e.getAsString());
    }
    static JsonObject object(JsonObject o,String... names){
        for(String k:names)if(o.has(k)&&!o.get(k).isJsonNull())return o.getAsJsonObject(k);
        return new JsonObject();
    }
    static JsonArray array(JsonObject o,String... names){
        for(String k:names)if(o.has(k)&&!o.get(k).isJsonNull())return o.getAsJsonArray(k);
        return new JsonArray();
    }
    static String key(JsonObject n){return token(get(n,"key",get(n,"Key",get(object(n,"props","a"),"Key",""))));}
    static String id(JsonObject n){return token(get(n,"id",get(n,"Id",get(object(n,"props","a"),"Id",key(n)))));}
    static String name(JsonObject n){
        var p=object(n,"props","a");
        return get(n,"name",get(n,"Name",get(p,"Name",get(p,"Title",key(n)))));
    }
    static String tag(JsonObject n){return token(get(n,"tag",get(n,"type","")));}
    static LocaleString local(String v){return new LocaleString(v);}
    @SuppressWarnings("removal")
    static void isolate(){
        var sm=System.getSecurityManager();
        if(sm==null)throw new IllegalStateException("sandbox-required");
        for(Permission p:List.of(new SocketPermission("localhost:1","connect"),new FilePermission("blocked","write"),new FilePermission("blocked","execute"))){
            try{sm.checkPermission(p);throw new IllegalStateException("unsafe-policy");}catch(SecurityException expected){}
        }
    }
    static final Map<Class<?>,Map<String,Method>> setters=new HashMap<>();
    static Map<String,Method> methods(Class<?> cls){
        Map<String,Method> result=new HashMap<>();
        for(Method m:cls.getMethods()){
            if(!m.getName().startsWith("set")||m.getParameterCount()!=1||m.getReturnType()!=void.class)continue;
            Class<?> type=m.getParameterTypes()[0];
            if(!(type==String.class||type==LocaleString.class||type==Integer.class||type==int.class||
                type==boolean.class||type==Boolean.class||type==BigDecimal.class||type.isEnum()))continue;
            result.putIfAbsent(m.getName().substring(3).toLowerCase(Locale.ROOT),m);
        }
        return result;
    }
    static Object value(Class<?> c,String v){
        if(c==String.class)return v;
        if(c==LocaleString.class)return local(v);
        if(c==Boolean.class||c==boolean.class){
            require(v.matches("(?i)true|false|0|1"),"invalid-boolean");
            return "true".equalsIgnoreCase(v)||"1".equals(v);
        }
        if(c.isEnum()){
            for(Object opt:c.getEnumConstants())if(((Enum<?>)opt).name().equals(v))return opt;
            throw new Invalid("invalid-enum");
        }
        require(v.matches("-?[0-9]{1,9}(?:[.][0-9]{1,8})?"),"invalid-number");
        if(c==BigDecimal.class)return new BigDecimal(v);
        return Integer.valueOf(v);
    }
    final Set<String> ids=new HashSet<>(), keys=new HashSet<>(), menuKeys=new HashSet<>();
    final Set<String> menuIds=new HashSet<>(), globalMenuIds=new HashSet<>(), reusedMenuIds=new HashSet<>();
    final Map<String,OperationColItem> operations=new HashMap<>();
    final Map<String,Field<?>> fields=new HashMap<>();
    final Map<String,JsonObject> fieldSources=new HashMap<>();
    final Set<String> entryIds=new HashSet<>();
    final List<String> unsupported=new ArrayList<>();
    final FormMetadata form=new FormMetadata();
    final EntityMetadata entity=new EntityMetadata();
    int count;
    final Set<String> dependencies=new LinkedHashSet<>();
    record Node(String id,String key,String tag,String parentId,ControlAp<?> control){}
    final List<Node> nodes=new ArrayList<>();
    static final Set<String> COLUMN_PARENTS=Set.of("ListGridViewAp","FastSearchGridViewAp","SchemeFilterViewAp","FilterGridViewAp","DataGridAp","MobTableAp");
    final List<String> standaloneFields=new ArrayList<>();
    void note(String where,String issue){if(unsupported.size()<256)unsupported.add(where+":"+issue);}
    void property(Object dest,String k,JsonElement raw,String owner){
        if(META.contains(k)||raw.isJsonNull())return;
        if(dest instanceof OperationColItem){
            if(!ACTION_KEYS.contains(k.toLowerCase(Locale.ROOT))){note(owner,"unsupported-property-"+token(k));return;}
        }else if(!KEYS.contains(k)){note(owner,"unsupported-property-"+token(k));return;}
        if(k.equals("GL")&&dest instanceof kd.bos.metadata.entity.commonfield.MuliLangTextField){
            // A true GL invokes isGlang2Text -> DataEntityExtPointProxy.create -> PluginDBProvider.
            if(!raw.isJsonPrimitive()||!Set.of("false","0").contains(raw.getAsString().toLowerCase(Locale.ROOT))){
                dependencies.add("multilang-plugin-context");note(owner,"offline-GL");return;
            }
        }
        if(k.equals("BaseEntityId")&&dest instanceof MulBasedataField){
            // MulBasedataField.createEditor() unconditionally resolves every non-null BaseEntityId through MetadataDao.
            dependencies.add("multi-basedata-entity-metadata");
            note(owner,"offline-BaseEntityId");
            return;
        }
        if(k.equals("RefLayout")&&dest instanceof kd.bos.metadata.entity.businessfield.AbstractBasedataField)
            k="LayoutId"; // SimplePropertyAttribute(name="RefLayout") on getLayoutId().
        if(!(dest instanceof OperationColItem)&&(k.equals("Lock")||k.equals("Visible"))){
            require(raw.isJsonPrimitive(),"invalid-"+k+"-"+owner);
            for(String state:(raw.getAsString().isBlank()?"":raw.getAsString()).split(",",-1))
                require(Set.of("","new","edit","view","submit","audit").contains(state)||(k.equals("Visible")&&Set.of("init","default","lookup").contains(state)),"invalid-"+k+"-"+owner);
        }
        Method method=setters.computeIfAbsent(dest.getClass(),NativePreview::methods).get(k.toLowerCase(Locale.ROOT));
        if(method==null){note(owner,"no-setter-"+k);return;}
        try{
            require(raw.isJsonPrimitive(),"scalar-required");
            String v=safe(raw.getAsString());
            Class<?> type=method.getParameterTypes()[0];
            if(v.isEmpty()&&type!=String.class&&type!=LocaleString.class)return;
            method.invoke(dest,value(type,v));
        }catch(Exception e){note(owner,"invalid-property-"+k);}
    }
    void fill(Object target,JsonObject n){
        JsonObject p=object(n,"props","a");
        if(!n.has("props")&&!n.has("a")&&n.has("type")){
            for(var item:n.entrySet())if(KEYS.contains(item.getKey()))p.add(item.getKey(),item.getValue());
        }
        require(p.size()<=180,"too-many-properties");
        for(var e:p.entrySet())property(target,e.getKey(),e.getValue(),id(n));
        for(String k:List.of("listFieldId","entityId"))
            if(n.has(k)&&!n.get(k).isJsonNull())property(target,Character.toUpperCase(k.charAt(0))+k.substring(1),n.get(k),id(n));
    }
    static void element(AbstractElement v,JsonObject n,String parent){
        v.setId(id(n));v.setKey(key(n));v.setName(local(name(n)));if(parent!=null)v.setParentId(parent);
    }
    static <T extends AbstractStyle> T edges(T box,JsonObject edges){
        if(edges.has("Top"))box.setTop(get(edges,"Top",""));
        if(edges.has("Right"))box.setRight(get(edges,"Right",""));
        if(edges.has("Bottom"))box.setBottom(get(edges,"Bottom",""));
        if(edges.has("Left"))box.setLeft(get(edges,"Left",""));
        return box;
    }
    static void style(ControlAp<?> c,JsonObject n){
        JsonObject css=object(n,"style");
        if(css.size()==0&&object(n,"props","a").has("Style")&&object(n,"props","a").get("Style").isJsonObject())
            css=object(object(n,"props","a"),"Style");
        if(css.size()==0)return;
        var s=new Style();
        if(css.has("Margin"))s.setMargin(edges(new Margin(),object(css,"Margin")));
        if(css.has("Padding"))s.setPadding(edges(new Padding(),object(css,"Padding")));
        if(css.has("Border"))s.setBorder(edges(new Border(),object(css,"Border")));
        c.setStyle(s);
    }
    void dropdown(ControlAp<?> parent,JsonObject n){
        require(++count<=MAX_NODES,"too-many-nodes");
        String tag=tag(n),child=id(n),owner=parent.getId();
        if(!tag.equals("DropdownItem")&&!tag.equals("OperationColItem")){note(child,"unsupported-subitem");return;}
        String scope=owner+"\n";
        require(!ids.contains(child)&&menuIds.add(scope+child)&&menuKeys.add(scope+key(n)),"duplicate-subitem");
        if(!globalMenuIds.add(child))reusedMenuIds.add(child);
        nodes.add(new Node(child,key(n),tag,owner,null));
        if(tag.equals("OperationColItem")){
            var item=new OperationColItem();
            item.setId(child);item.setOperationName(local(name(n)));fill(item,n);
            if(parent instanceof OperationColumnAp col)col.getOperationColItems().add(item);
            else if(parent instanceof ListOperationColumnAp col)col.getOperationColItems().add(item);
            else if(parent instanceof kd.bos.metadata.form.control.grid.column.OperationDataGridColumnAp col)col.getOperationColItems().add(item);
            else {note(child,"unsupported-subitem-parent");return;}
            operations.put(scope+child,item);
            return;
        }
        var item=new DropdownItem();item.setId(child);item.setKey(key(n));item.setTitle(local(name(n)));fill(item,n);
        if(parent instanceof ButtonAp button)button.getDropdownItems().add(item);
        else if(parent instanceof TabPageAp tab)tab.getTabPageOperationItems().add(item);
        else note(child,"unsupported-subitem-parent");
    }
    static boolean standalone(Field<?> item){return item instanceof BasedataField||item instanceof MulBasedataField;}
    void field(FieldAp control,JsonObject n,String entry){
        JsonObject f=object(n,"field","ent");require(f.size()>0,"missing-field-"+id(n));
        String fid=id(f);
        require(!entryIds.contains(fid),"ambiguous-field");
        if(fields.containsKey(fid)){
            Field<?> found=fields.get(fid);
            require(Objects.equals(found.getParentId(),entry)&&fieldSources.get(fid).equals(f),"ambiguous-field");
        }else{
            Object raw=StandardTags.create(tag(f));require(raw instanceof Field<?>,"unsupported-field-"+tag(f));
            Field<?> item=(Field<?>)raw;
            element(item,f,entry);fill(item,f);
            fields.put(fid,item);fieldSources.put(fid,f);
            if(standalone(item)){
                // The SDK supports standalone editor generation. Entity binding otherwise initiates a metadata lookup.
                if(item instanceof kd.bos.metadata.entity.businessfield.OrgField)dependencies.add("organization-entity-metadata");
            }else entity.getItems().add(item);
        }
        if(standalone(fields.get(fid)))standaloneFields.add(key(n));
        control.setFieldId(fid);control.setField(fields.get(fid));
    }
    ControlAp<?> node(JsonObject n,String parent,String entry,int depth){
        require(++count<=MAX_NODES&&depth<=MAX_DEPTH,"tree-limit");
        String tag=tag(n),uid=id(n);Object raw=StandardTags.create(tag);
        require(raw instanceof ControlAp<?>,"unsupported-control-"+tag);
        var ctl=(ControlAp<?>)raw;
        require((parent==null)==(ctl instanceof FormAp),"invalid-form-root");
        require(!globalMenuIds.contains(uid)&&ids.add(uid)&&keys.add(key(n).toLowerCase(Locale.ENGLISH)),"duplicate-node");
        element(ctl,n,parent);fill(ctl,n);style(ctl,n);
        nodes.add(new Node(uid,key(n),tag,parent,ctl));
        if(ctl instanceof kd.bos.metadata.list.BillListAp)dependencies.add("list-entity-metadata");
        if(ctl instanceof AttachmentPanelAp)dependencies.add("attachment-cache");
        if(ctl instanceof kd.bos.metadata.report.ReportListAp)dependencies.add("report-default-rule-id-service");
        if(ctl instanceof EntryAp ap&&!(ctl instanceof kd.bos.metadata.report.ReportListAp)){
            JsonObject source=object(n,"field","ent");
            require(source.size()>0,"missing-entry-"+uid);
            Object metadata=StandardTags.create(tag(source));
            require(metadata instanceof EntryEntity,"unsupported-entry-"+tag(source));
            require(!fields.containsKey(id(source))&&entryIds.add(id(source)),"ambiguous-entry");
            var row=(EntryEntity)metadata;
            element(row,source,entry);fill(row,source);entity.getItems().add(row);
            entry=id(source);ap.setEntryId(entry);
        }else if(ctl instanceof FieldAp ap)field(ap,n,entry);
        form.getItems().add(ctl);
        for(var x:array(n,"DropdownItems","TabPageOperationItems","OperationColItems","actions"))dropdown(ctl,x.getAsJsonObject());
        for(var x:array(n,"children","kids")){
            JsonObject child=x.getAsJsonObject();
            if(Set.of("DropdownItem","OperationColItem").contains(tag(child)))dropdown(ctl,child);
            else node(child,uid,entry,depth+1);
        }
        return ctl;
    }
    static Map<String,JsonObject> children(JsonObject parent){
        Map<String,JsonObject> items=new HashMap<>();
        for(String group:List.of("items","columns","children")){
            String key=group.equals("items")?"id":"dataIndex";
            if(!parent.has(group)||!parent.get(group).isJsonArray())continue;
            for(var item:parent.getAsJsonArray(group)){
                if(!item.isJsonObject())continue;
                var object=item.getAsJsonObject();
                if(object.has(key)&&object.get(key).isJsonPrimitive())items.put(object.get(key).getAsString(),object);
            }
        }
        return items;
    }
    void classify(JsonObject client,Map<String,Object> out){
        var skip=new ArrayList<Map<String,Object>>();
        var columns=new ArrayList<Map<String,Object>>();
        var menus=new ArrayList<Map<String,Object>>();
        var clientKeys=new LinkedHashMap<String,String>();
        Map<String,Node> parents=new HashMap<>();
        Map<String,Map<String,JsonObject>> indexed=new HashMap<>();
        for(var node:nodes){
            Node parent=parents.get(node.parentId);
            if(node.control!=null)parents.put(node.id,node);
            String sdkKey=node.control==null?node.key:node.control.getKey();
            if(!reusedMenuIds.contains(node.id))clientKeys.put(node.id,sdkKey);
            else clientKeys.merge(node.id,sdkKey,(a,b)->a.equals(b)?a:"");
            Map<String,JsonObject> owner=indexed.get(node.parentId);
            JsonObject found=parent==null?client:owner==null?null:owner.get(sdkKey);
            if(node.control==null&&(!operations.isEmpty()||!reusedMenuIds.isEmpty())){
                var item=new LinkedHashMap<String,Object>();
                item.put("parentId",node.parentId);item.put("id",node.id);item.put("key",node.key);item.put("tag",node.tag);
                var op=operations.get(node.parentId+"\n"+node.id);
                if(op!=null)item.put("client",op.createControl());
                else if(found!=null)item.put("client",found);
                menus.add(item);
                if(op!=null)continue;
            }
            if(found!=null&&node.control!=null)indexed.put(node.id,children(found));
            boolean separate=parent!=null&&COLUMN_PARENTS.contains(parent.tag);
            if((separate||node.control instanceof EntryFieldAp||node.control instanceof OperationColumnAp||node.control instanceof EntryFieldGroupAp||node.control instanceof EntryFieldContainerAp)&&node.control!=null){
                var c=new LinkedHashMap<String,Object>();
                c.put("id",node.id);c.put("key",node.key);c.put("tag",node.tag);c.put("parentKey",parent.key);
                if(separate)try{c.put("client",node.control.createControl());}catch(Exception|LinkageError e){note(node.id,"column-"+e.getClass().getSimpleName());}
                else if(found!=null)c.put("client",found);
                columns.add(c);
            }
            if(found!=null)continue;
            String why;
            if(parent!=null&&owner==null)why="ancestor";
            else if(node.control!=null&&node.control.isHidden())why="hidden";
            else if(node.control!=null&&(node.control.getVisible()==null||node.control.getVisible().isBlank()))why="empty-visible";
            else if(separate)why="view-column";
            else why="sdk-omitted";
            if(reusedMenuIds.contains(node.id))skip.add(Map.of("id",node.id,"key",node.key,"tag",node.tag,"reason",why,"parentId",node.parentId));
            else skip.add(Map.of("id",node.id,"key",node.key,"tag",node.tag,"reason",why));
        }
        clientKeys.values().removeIf(String::isEmpty);
        if(!menus.isEmpty())out.put("menuItems",menus);
        out.put("skipped",skip);out.put("columns",columns);out.put("clientKeys",clientKeys);
    }
    Map<String,Object> generate(JsonObject req){
        JsonObject n=object(req,"root");require(n.size()>0,"root-required");
        Map<String,Object> out=new LinkedHashMap<>();
        if(req.has("id")){require(req.get("id").isJsonPrimitive(),"invalid-request-id");out.put("id",req.get("id"));}
        var entityRoot=switch(tag(n)){
            case "BillFormAp","MobileBillFormAp","LogBillFormAp"->new BillEntity();
            case "BasedataFormAp"->new BaseEntity();
            case "ReportFormAp"->new ReportEntity();
            default->new MainEntity();
        };
        form.beginInit();form.setId(id(n));form.setKey(key(n));form.setName(local(name(n)));form.setEntityId(id(n));
        entity.beginInit();entity.setId(id(n));entity.setKey(key(n));entity.setName(local(name(n)));
        element(entityRoot,n,null);entity.getItems().add(entityRoot);
        FormAp root=(FormAp)node(n,null,id(n),0);
        entity.endInit();entity.createIndex();form.endInit();form.createIndex();form.bindEntityMetadata(entity);
        out.put("design",form.builderDesgnerControls());
        List<Integer> types=new ArrayList<>();
        Object client=null;
        out.put("standaloneFields",standaloneFields);
        if(dependencies.isEmpty())try{
            for(RuntimeFormMeta m:form.buildRuntimeMetadata("local")){
                types.add(m.getType());
                if(m.getType()==5&&root.getKey().equals(m.getKey()))client=JsonParser.parseString(m.getData()).getAsJsonObject();
            }
        }catch(Exception|LinkageError e){dependencies.add("buildRuntimeMetadata-"+e.getClass().getSimpleName());}
        out.put("mode",client==null?"createControl":"buildRuntimeMetadata");
        if(client==null)client=root.createControl();
        out.put("runtimeDependencies",dependencies);
        var mapped=client instanceof JsonObject obj?obj:JSON.toJsonTree(client).getAsJsonObject();
        classify(mapped,out);
        out.put("client",mapped);out.put("types",types);out.put("nodes",count);
        out.put("unsupported",unsupported);out.put("ok",true);return out;
    }
    static String run(String line){
        try{
            require(line.length()<=MAX_LINE,"request-too-large");
            JsonObject req=JsonParser.parseString(line).getAsJsonObject();
            return JSON.toJson(new NativePreview().generate(req));
        }catch(Exception|LinkageError|StackOverflowError e){
            return JSON.toJson(Map.of("ok",false,"unsupported",List.of(e instanceof Invalid?e.getMessage():e.getClass().getSimpleName())));
        }
    }
    public static void main(String[]args)throws Exception{
        PrintStream protocol=System.out;
        System.setOut(new PrintStream(OutputStream.nullOutputStream()));
        isolate();
        try(var in=new BufferedReader(new InputStreamReader(System.in,StandardCharsets.UTF_8))){
            String line;while((line=in.readLine())!=null){protocol.println(run(line));protocol.flush();}
        }
    }
}
