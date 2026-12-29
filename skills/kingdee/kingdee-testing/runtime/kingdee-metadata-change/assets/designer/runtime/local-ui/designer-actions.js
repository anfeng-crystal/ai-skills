// The installed Monaco editor compiles its own source. Only inspect the syntax tree here.
// No user code is evaluated, installed into BOS, or forwarded to a network or JVM.
function localPageActions(request,owner,active){
 'use strict';
 const root=request.data.formmeta.Items[0];
 let script=request.localScript?JSON.parse(request.localScript):null;
 const keyOf=n=>n?.type==='MemberExpression'&&!n.computed&&n.property.type==='Identifier'?n.property.name:'';
 const isThis=n=>n?.type==='ThisExpression';
 function field(n){
  if(n?.type!=='CallExpression'||keyOf(n.callee)!=='$'||!isThis(n.callee.object)||n.arguments.length!==1)return;
  const id=n.arguments[0];
  if(id.type==='StringLiteral'&&/^[a-zA-Z_][\w.]{0,79}$/.test(id.value))return id.value
 }
 function service(call){
  if(call?.type!=='CallExpression')return;
  const method=keyOf(call.callee),receiver=call.callee.object,params=call.arguments;
  if(method==='showMessage'&&keyOf(receiver)==='utils'&&isThis(receiver.object)&&params.length===1&&params[0].type==='StringLiteral')
   return {action:'message',target:'',value:params[0].value};
  const target=field(receiver);if(!target)return;
  const [v,w]=params;
  if(method==='setValue'&&params.length===1){
   if(v.type==='NullLiteral')return {action:'clear',target,value:''};
   if(v.type==='StringLiteral')return {action:'set',target,value:v.value};
   if(v.type==='BooleanLiteral'||v.type==='NumericLiteral'&&Number.isFinite(v.value)&&Number.isSafeInteger(v.value))
    return {action:'formula',target,value:target+'='+v.value};
   if(v.type==='CallExpression'&&keyOf(v.callee)==='getValue'&&v.arguments.length===0&&field(v.callee.object))
    return {action:'formula',target,value:target+'='+field(v.callee.object)}
  }
  if(method==='set'&&params.length===2&&v.type==='StringLiteral'&&w.type==='BooleanLiteral'){
   const actions={Visible:['hide','show'],Enabled:['lock','unlock'],Locked:['unlock','lock'],MustInput:['optional','require']};
   if(Object.hasOwn(actions,v.value))return {action:actions[v.value][Number(w.value)],target,value:''}
  }
 }
 function convert(code){
  const {program}=window.Babel.transform(code,{ast:true,code:false,sourceType:'script',babelrc:false,configFile:false}).ast;
  const out=[],unsupported=node=>{throw Error('第 '+(node?.loc?.start.line||1)+' 行包含需在平台验证的脚本')};
  function block(body,scope,event){
   for(const node of body){
    if(node.type==='EmptyStatement')continue;
    const call=node.expression;
    if(node.type!=='ExpressionStatement'||call?.type!=='CallExpression')unsupported(node);
    const method=keyOf(call.callee),target=field(call.callee.object);
    if(event==='didMount'&&target&&['onClick','onItemClick','onInit','onValueChange','onTableRowClick','onTableRowDoubleClick'].includes(method)){
     const cb=call.arguments[0];
     if(call.arguments.length!==1||cb.type!=='ArrowFunctionExpression'||cb.async||cb.params.some(n=>n.type!=='Identifier')||cb.body.type!=='BlockStatement')unsupported(node);
     block(cb.body.body,target,method);continue
    }
    const action=service(call);if(!action||action.value.length>1600||out.length>=200)unsupported(node);
    out.push({kind:'event',origin:'script',scope,event,enabled:true,description:'页面脚本 · '+event,condition:'true',yes:[action],no:[]})
   }
  }
  const names=new Set();
  for(const fn of program.body){
   if(fn.type==='EmptyStatement')continue;
   if(fn.type!=='FunctionDeclaration'||fn.generator||fn.async||fn.params.length||!['didMount','willUnmount'].includes(fn.id.name)||names.has(fn.id.name))unsupported(fn);
   names.add(fn.id.name);block(fn.body.body,root.Key,fn.id.name)
  }
  return out
 }
 function report(note){
  if(active())owner.scriptState(window,script?.enabled,script?.rows?.length||0,script?.reason||'',note)
 }
 const modal=new MutationObserver(()=>{
  if(!active())return;
  frameElement.classList.toggle('script-open',!!document.querySelector('#formdesigner .monaco-editor'))
 });
 function observe(){
  const host=document.getElementById('formdesigner');
  if(host)modal.observe(host,{childList:true,subtree:true});
  report()
 }
 function api(path,body){
  if(!active())return [];
  const params=new URLSearchParams(body),id=params.get('scriptId');
  if(path==='/metadata/loadPageJsScript.do'){
   const ids=JSON.parse(id);
   return script&&Array.isArray(ids)&&ids.length===1?[{id:ids[0],scriptContent:script.content}]:[]
  }
  try{
   const content=params.get('scriptContent');
   if(!/^[a-zA-Z0-9_.+/$=-]{1,100}$/.test(id||'')||!content||content.length>380000)throw Error();
   const raw=JSON.parse(content);
   if(raw.Encode!=='base64'||typeof raw.Source!=='string'||typeof raw.Compile!=='string')throw Error();
   const code=new TextDecoder('utf-8',{fatal:true}).decode(Uint8Array.from(atob(raw.Source),c=>c.charCodeAt(0)));
   let rows=[],reason='';
   try{rows=convert(code)}catch(e){reason=/^第 \d+ 行/.test(e.message)?e.message:'本机无法转换这段脚本'}
   script={id,content,rows,reason,enabled:!!script?.enabled&&rows.length>0&&!reason};
   report(true);return {success:true}
  }catch{return {success:false,errorMessage:'未保存。请检查脚本内容与长度。'}}
 }
 function prepare(data){
  if(!script)return;
  const formId=data.formmeta.Id||root.Id;
  data.formmeta.Items[0].JSPlugins=[{_Type_:'JSPlugin',FPK:script.id,ClassName:formId+'_local',Enabled:script.enabled}]
 }
 return {observe,prepare,api,stop:()=>modal.disconnect(),value:()=>script?JSON.stringify(script):'',
  toggle:()=>{if(!script?.rows.length||script.reason)return;script.enabled=!script.enabled;report(true)}}
}
