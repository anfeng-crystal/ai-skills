import java.util.*;
import java.util.regex.Pattern;
import java.math.BigDecimal;
import com.google.gson.*;
import kd.bos.dataentity.entity.DynamicObject;
import kd.bos.dataentity.entity.LocaleString;
import kd.bos.entity.MainEntityType;
import kd.bos.entity.BasedataEntityType;
import kd.bos.entity.property.ParentBasedataProp;
import kd.bos.metadata.entity.commonfield.Field;
import kd.bos.metadata.entity.commonfield.IntegerField;
import kd.bos.metadata.entity.commonfield.MuliLangTextField;
import kd.bos.metadata.entity.commonfield.TextField;

/** A single optional, read-only parent relation in an otherwise independent synthetic head. */
final class TreeReference {
    static final String KEY="parent";
    static final List<String> FIELDS=List.of("level","number","longnumber","name","fullname");
    static final Pattern PATH=Pattern.compile("(?<![A-Za-z0-9_.])parent[.](?:level|number|longnumber|name|fullname)(?![A-Za-z0-9_.])");
    final DynamicObject selected;
    static boolean approved(String name){return PATH.matcher(name).matches();}
    static void register(MainEntityType type,String key){
        Field<?> field=switch(key){
            case "level" -> new IntegerField();
            case "number","longnumber" -> new TextField();
            case "name","fullname" -> new MuliLangTextField();
            default -> throw new NativeRules.Pending("unknown-parent-field");
        };
        field.setId(key);field.setKey(key);field.setFieldName("F"+key);field.setName(new LocaleString(key));
        field.registerProperty(type);
    }
    static Object typed(String key,Object v){
        if(v==null)return null;
        if(key.equals("level")){
            if(v instanceof String text && text.isBlank())return null;
            NativeRules.require(v instanceof Number||(v instanceof String s&&s.matches("-?[0-9]{1,10}")),"invalid-level");
            try{return new BigDecimal(v.toString()).intValueExact();}
            catch(ArithmeticException|NumberFormatException ex){throw new NativeRules.Pending("invalid-level");}
        }
        NativeRules.require(v instanceof String,"invalid-tree-text");
        return key.equals("name")||key.equals("fullname")?new LocaleString((String)v):v;
    }
    TreeReference(MainEntityType root,JsonElement input){
        NativeRules.require(input.isJsonNull()||input.isJsonObject(),"invalid-parent");
        BasedataEntityType type=new BasedataEntityType();type.beginInit();type.setName("offlineparent");
        for(String key:FIELDS)register(type,key);
        type.endInit();
        ParentBasedataProp property=new ParentBasedataProp();
        property.setName(KEY);property.setComplexType(type);root.registerComplexProperty(property);
        if(input.isJsonNull()){selected=null;return;}
        JsonObject data=input.getAsJsonObject();
        NativeRules.require(FIELDS.containsAll(data.keySet()),"unknown-parent-field");
        selected=new DynamicObject(type);
        for(String key:FIELDS)if(data.has(key))selected.set(key,typed(key,NativeRules.scalar(data.get(key))));
    }
}
