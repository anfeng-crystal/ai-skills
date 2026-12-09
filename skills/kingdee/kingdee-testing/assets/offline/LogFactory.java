package kd.bos.logging;

import java.lang.reflect.Proxy;

/** Test JVM only. Keep SDK Log signatures without initializing the configuration service. */
public final class LogFactory {
    public static int warnings;
    private static final Log LOG = (Log) Proxy.newProxyInstance(
            Log.class.getClassLoader(), new Class<?>[] {Log.class}, (proxy, method, args) -> {
                String name = method.getName();
                if ("warn".equals(name) || "error".equals(name)) {
                    warnings++;
                }
                if ("equals".equals(name)) return proxy == args[0];
                if ("hashCode".equals(name)) return System.identityHashCode(proxy);
                if ("toString".equals(name)) return "OfflineLog";
                if (method.getReturnType() == boolean.class) {
                    return "isWarnEnabled".equals(name) || "isErrorEnabled".equals(name);
                }
                return null;
            });

    public static Log getLog(Class<?> type) { return LOG; }
    public static Log getLog(Class<?> type, String name) { return LOG; }
    public static Log getLog(String name) { return LOG; }
}
