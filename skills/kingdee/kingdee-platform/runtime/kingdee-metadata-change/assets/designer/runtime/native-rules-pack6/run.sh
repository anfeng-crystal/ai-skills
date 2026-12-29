#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 077
R="${KINGDEE_DESIGNER_HOME:-${COSMIC_HOME:-$HOME/utils/cosmic_zhgd}}/mservice-cosmic/lib"
export CLASSPATH=".:$R/bos/*:$R/lib/*:$R/trd/*"
if command -v mise >/dev/null 2>&1; then
    JAVA="$(mise which java)"
else
    JAVA="$(command -v java)"
fi
if [ ! -s PackActions.class ] || [ PackActions.java -nt PackActions.class ] || [ ! -s ReferenceInputs.class ] || [ ReferenceInputs.java -nt ReferenceInputs.class ] || [ ! -s TreeReference.class ] || [ TreeReference.java -nt TreeReference.class ] || [ ! -s NativeRules.class ] || [ ! -s LocalLog.class ] || [ NativeRules.java -nt NativeRules.class ] || [ LocalLog.java -nt LocalLog.class ]; then
   "$(dirname "$JAVA")/javac" -proc:none -encoding UTF-8 LocalLog.java TreeReference.java ReferenceInputs.java PackActions.java NativeRules.java
fi
exec env -i CLASSPATH="$CLASSPATH" "$JAVA" -Xms32m -Xmx256m -Dfile.encoding=UTF-8 -Djava.awt.headless=true \
    -Dorg.slf4j.simpleLogger.defaultLogLevel=error -DappName=offline -DclusterName=offline -Dlogfactory.className=LocalLog \
    -Dsdk.lib="$R" -Djava.security.manager -Djava.security.policy==local.policy NativeRules
