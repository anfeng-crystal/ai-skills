import kd.bos.logging.Log;
import kd.bos.logging.LogFactory;
import java.lang.reflect.Proxy;
/** Offline SDK log sink. Do not initialize a server logging or tenant configuration service. */
public final class LocalLog extends LogFactory {
    protected Log _getLog(String name){
        return (Log)Proxy.newProxyInstance(LocalLog.class.getClassLoader(),new Class<?>[]{Log.class},
            (obj,method,args)-> method.getReturnType() == boolean.class ? Boolean.FALSE : null);
    }
}
