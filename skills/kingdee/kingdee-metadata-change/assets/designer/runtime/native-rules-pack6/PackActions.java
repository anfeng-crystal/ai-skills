import com.google.gson.*;
import java.util.*;
import kd.bos.entity.datamodel.RaiseEventType;
import kd.bos.entity.rule.BR;
import kd.bos.metadata.entity.rule.*;

/** Parse the SDK's two TakeValueId lists. Only scalar SetEqutionAction reaches the local model. */
final class PackActions {
    private final NativeRules model;
    private final Map<String,Object> log;
    private final List<Map<String,Object>> deferred=new ArrayList<>();
    private final boolean hasTake;
    private int absent;
    PackActions(NativeRules model,JsonObject r,Map<String,Object> log){
        this.model=model;this.log=log;
        boolean take=false;
        if(model.references.present())for(String side:List.of("trueActions","falseActions"))
            for(JsonElement n:NativeRules.array(r,side))
                if("TakeBasePropertyAction".equals(NativeRules.str(n.getAsJsonObject(),"tag","")))take=true;
        hasTake=take;
    }
    void clearTarget(String key){
        if(model.writable(key)||model.references.has(key))return;
        // SDK ClearValueAction returns before setValue when getProperty is null. Report this explicitly.
        NativeRules.require(hasTake&&!model.knownField(key)&&model.meta.getProperty(key)==null,"unknown-clear-target");
        log.put("absentClearTargets",++absent);
    }
    boolean timeFormula(String formula){
        return hasTake&&formula.trim().matches("(?i)NOW\\s*[(]\\s*[)]");
    }
    private static boolean onlyEmpty(JsonObject options){
        String s=NativeRules.str(options,"OnlyEmptyRow","false");
        return switch(s.toLowerCase(Locale.ROOT)){
            case "false","0" -> false;case "true","1" -> true;
            default -> throw new NativeRules.Pending("invalid-only-empty-row");
        };
    }
    BizRuleAction mapping(JsonObject p,boolean take){
        var expr=NativeRules.array(p,"Expression");var names=NativeRules.array(p,"FieldName");
        int n=expr.size();
        NativeRules.require(n>=1&&n<=128&&names.size()==n,"invalid-mapping-pairs");
        List<TakeValueId> fields=new ArrayList<>(),options=new ArrayList<>();
        for(int i=0;i<n;i++){
            JsonObject pair=expr.get(i).getAsJsonObject(),flags=names.get(i).getAsJsonObject();
            String src=NativeRules.str(pair,"SrcField","");
            String target=NativeRules.ident(NativeRules.str(pair,"TargetField",""));
            if(take){
                String[] pieces=src.split("[.]",-1);
                NativeRules.require(pieces.length>=2&&pieces.length<=4&&model.references.has(pieces[0]),"invalid-take-source");
                for(String part:pieces)NativeRules.ident(part);
                NativeRules.require(model.writable(target)||model.references.has(target),"invalid-take-target");
            }else{
                NativeRules.require(model.writable(NativeRules.ident(src))&&model.writable(target),"invalid-copy-fields");
                NativeRules.require(model.meta.getProperty(src).getPropertyType()==model.meta.getProperty(target).getPropertyType(),
                                    "copy-type-conversion-required");
            }
            var entry=new TakeValueId();entry.setId("source"+i);
            entry.setSrcField(src);entry.setTargetField(target);fields.add(entry);
            var option=new TakeValueId();option.setId("option"+i);option.setOnlyEmptyRow(onlyEmpty(flags));options.add(option);
        }
        if(take){
            var desc=new TakeBasePropertyAction();desc.setExpression(fields);desc.setFieldName(options);return desc;
        }
        var desc=new SetEqutionAction();desc.setExpression(fields);desc.setFieldName(options);return desc;
    }
    void inspect(BR b){
        for(boolean side:new boolean[]{true,false})for(var action:side?b.getTrueActions():b.getFalseActions()){
            // The platform serializes nested TakeValueId records to object maps before BRAction.setParameter.
            if(action.get("expression") instanceof List<?> entries){
                var mappings=new ArrayList<Map<String,Object>>();
                for(Object node:entries){
                    NativeRules.require(node instanceof TakeValueId,"invalid-sdk-mapping");
                    var pair=(TakeValueId)node;
                    mappings.add(NativeRules.obj("srcField",pair.getSrcField(),"targetField",pair.getTargetField()));
                }
                action.put("expression",mappings);
            }
            String reason=blocked(action);
            if(reason==null)continue;
            int mask=((Number)action.get("ret")).intValue();
            deferred.add(NativeRules.obj("when",side,"ret",mask,"reason",reason));
        }
        if(!deferred.isEmpty())log.put("deferredActions",deferred);
    }
    private String blocked(Map<String,Object> action){
        if("kd.bos.entity.rule.TakeBasePropertyAction".equals(action.get("class")))return "reference-data-required";
        if("kd.bos.entity.rule.FormulaAction".equals(action.get("class"))&&timeFormula(String.valueOf(action.get("formula"))))
            return "business-time-required";
        return null;
    }
    boolean dispatchable(BR b,boolean condition,RaiseEventType event){
        if(deferred.isEmpty())return true;
        for(var item:deferred)if(item.get("when").equals(condition)&&((int)item.get("ret")&event.getValue())!=0)
            throw new NativeRules.Pending((String)item.get("reason"));
        // Dependency collection and event filtering above run on original metadata. Block access to all external actions.
        b.getTrueActions().removeIf(a->blocked(a)!=null);
        b.getFalseActions().removeIf(a->blocked(a)!=null);
        var active=condition?b.getTrueActions():b.getFalseActions();
        if(active.stream().anyMatch(a->(((Number)a.get("ret")).intValue()&event.getValue())!=0))return true;
        log.put("status","condition-unmatched");return false;
    }
}
