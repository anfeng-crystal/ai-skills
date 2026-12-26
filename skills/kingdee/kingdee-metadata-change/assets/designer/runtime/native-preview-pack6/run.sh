#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 077
R="${KINGDEE_DESIGNER_HOME:-${COSMIC_HOME:-$HOME/utils/cosmic_zhgd}}/mservice-cosmic/lib"
export CLASSPATH=".:$R/bos/*:$R/lib/*:$R/trd/*"
if command -v mise >/dev/null 2>&1; then JAVA="$(mise which java)"; else JAVA="$(command -v java)"; fi
for part in NativePreview StandardTags LocalLog; do
    if [ ! -s "$part.class" ] || [ "$part.java" -nt "$part.class" ]; then
        "$(dirname "$JAVA")/javac" -proc:none -encoding UTF-8 LocalLog.java StandardTags.java NativePreview.java
        break
    fi
done
exec env -i CLASSPATH="$CLASSPATH" "$JAVA" -Xms32m -Xmx256m -Dfile.encoding=UTF-8 -Djava.awt.headless=true \
    -Dorg.slf4j.simpleLogger.defaultLogLevel=error -DappName=offline -DclusterName=offline -Dlogfactory.className=LocalLog \
    -Dsdk.lib="$R" -Djava.security.manager -Djava.security.policy==local.policy NativePreview
