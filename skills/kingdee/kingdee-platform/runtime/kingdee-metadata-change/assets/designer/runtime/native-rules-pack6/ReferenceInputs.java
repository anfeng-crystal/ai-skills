import com.google.gson.*;
import java.util.*;
import java.util.regex.*;
import kd.bos.dataentity.entity.DynamicObject;
import kd.bos.entity.BasedataEntityType;
import kd.bos.entity.MainEntityType;
import kd.bos.entity.property.BasedataProp;
import kd.bos.entity.property.LongProp;

/** Named, local primary keys only. Never fetches a reference or dereferences a selected object's children. */
final class ReferenceInputs {
    private static final String NAME="[A-Za-z_][A-Za-z0-9_]{0,79}";
    private static final Pattern PATH=Pattern.compile("(?<![A-Za-z0-9_.])("+NAME+")[.](?:("+NAME+")[.])?id(?![A-Za-z0-9_.])");
    private final Map<String,DynamicObject> selections=new HashMap<>();
    private final Set<String> cleared=new LinkedHashSet<>();
    ReferenceInputs(MainEntityType root,JsonObject request,JsonObject values,boolean tree){
        if(!request.has("references"))return;
        JsonElement raw=request.get("references");
        NativeRules.require(raw.isJsonObject()&&raw.getAsJsonObject().size()<=128,"invalid-references");
        Set<String> aliases=new HashSet<>();
        for(String name:values.keySet())NativeRules.require(aliases.add(name.toLowerCase(Locale.ROOT)),"duplicate-field-alias");
        var nested=new HashMap<String,Set<String>>();
        var paths=PATH.matcher(request.toString());
        var declared=raw.getAsJsonObject().keySet();
        int pairs=0;
        while(paths.find()){
            String outer=paths.group(1),inner=paths.group(2);
            if(inner!=null&&!inner.equalsIgnoreCase("id")&&declared.contains(outer)&&declared.contains(inner)
                  &&nested.computeIfAbsent(outer,k->new HashSet<>()).add(inner)){
                NativeRules.require(++pairs<=128,"too-many-reference-paths");
            }
        }
        var leaf=type("localkey");leaf.endInit();
        for(var e:raw.getAsJsonObject().entrySet()){
            String key=NativeRules.ident(e.getKey());
            NativeRules.require(values.has(key)&&values.get(key).isJsonNull(),"reference-value-must-be-null");
            NativeRules.require(!tree||(!key.equalsIgnoreCase("parent")&&!TreeReference.FIELDS.contains(key)),"reference-parent-conflict");
            var type=type("localreference"+selections.size());
            for(String child:nested.getOrDefault(key,Set.of())){
                var p=new BasedataProp();p.setName(child);p.setComplexType(leaf);type.registerComplexProperty(p);
            }
            type.endInit();
            var prop=new BasedataProp();prop.setName(key);prop.setComplexType(type);root.registerComplexProperty(prop);
            DynamicObject selected=null;
            if(!e.getValue().isJsonNull()){
                JsonElement item=e.getValue();
                NativeRules.require(item.isJsonObject()&&item.getAsJsonObject().keySet().equals(Set.of("id")),"invalid-reference-object");
                JsonElement id=item.getAsJsonObject().get("id");
                NativeRules.require(id.isJsonPrimitive()&&id.getAsString().matches("[1-9][0-9]{0,18}"),"invalid-reference-id");
                long n;
                try{n=Long.parseLong(id.getAsString());}
                catch(NumberFormatException ignored){throw new NativeRules.Pending("invalid-reference-id");}
                selected=new DynamicObject(type);selected.set("id",n);
            }
            selections.put(key,selected);
        }
    }
    private static BasedataEntityType type(String name){
        var t=new BasedataEntityType();t.beginInit();t.setName(name);
        var pk=new LongProp();pk.setName("id");t.addProperty(pk);return t;
    }
    boolean has(String key){return selections.containsKey(key);}
    boolean present(){return !selections.isEmpty();}
    DynamicObject get(String key){return selections.get(key);}
    void clear(String key){selections.put(key,null);cleared.add(key);}
    Set<String> cleared(){return cleared;}
    boolean approved(String name){
        Matcher m=PATH.matcher(name);
        if(!m.matches()||!has(m.group(1)))return false;
        if(m.group(2)==null)return true;
        if(m.group(2).equalsIgnoreCase("id")||!has(m.group(2)))return false;
        // A second hop below a selected value requires the actual associated record.
        NativeRules.require(get(m.group(1))==null,"reference-data-required");
        return true;
    }
    String checkedBody(String text){
        return PATH.matcher(text).replaceAll(m->approved(m.group())?"referencekey":m.group());
    }
}
