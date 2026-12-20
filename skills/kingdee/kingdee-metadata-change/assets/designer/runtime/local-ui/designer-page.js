// Local host for the same BOS formdesigner control as the development platform.
// Use its own submit validation event to read a snapshot. No POST leaves this document.
(()=>{
 'use strict';
 const owner=parent!==window&&parent.nativeUI;
 if(!owner)return;
 const request=owner.input();
 if(request?.kind!=='form'||!request.classic)return;
 const active=()=>owner.current(window),notice=(s,bad=false)=>{if(active())owner.message(s,bad)};
 // Preserve the platform viewport for its 801px mobile media query, even with the local toolbar.
 const bar=parent.document.querySelector('#vendorLayer header'),container=document.getElementById('kingdee-container');
 const toolbarHeight=()=>{const h=bar.getBoundingClientRect().height;container.style.height='calc(100% - '+h+'px)';container.style.position='relative';container.style.top=h+'px'};
 const report=request.data.modelType==='ReportFormModel';
 if(report)container.classList.add('with-report');
 if(request.part==='ListMeta'&&request.data.formmeta.Items[0]._Type_==='FormAp')container.classList.add('with-card-view');
 const toolbarObserver=new ResizeObserver(toolbarHeight);
 toolbarHeight();toolbarObserver.observe(bar);
 const actions=localPageActions(request,owner,active);
 const clone=structuredClone,source=request.data;
 const mobile=request.part?.startsWith('Mob')||source.modelType.startsWith('Mobile');
 const stamp='local'+crypto.randomUUID().replaceAll('-','');
 const key='formdesigner',saveId='local_designer_collect';
 window.__kd_cdnPath__=location.origin;
 let pending,timer,baseline,latest,stopped=false;
 const info={client:{type:'dynamicform',gr:1,dr:'column',id:'localdesigner',wr:false,ai:'stretch',items:[
   {type:key,id:key,gr:1,wr:false},
   {type:'button',id:saveId,cv:true,showStyle:0,text:{zh_CN:'保存到本地'},controlLoading:true,opk:'save',h:{zh_CN:'1px'},sk:0}
  ]},config:{pageId:stamp,appId:'local-designer',formId:'localdesigner',type:'kdform',version:stamp,status:0,
    langSetting:{defaultLang:'zh_CN',langInfo:[]},openStyle:{showType:6},caption:{zh_CN:'本地设计器'}}};
 function openData(){
  const data=clone(source);
  data.isPC=!mobile;data.designer=request.part||'FormMeta';
  function tree(items){
   if(!items?.length)return {};
   const parents=new Map();
   for(const el of items){
    if(!parents.has(el.ParentId))parents.set(el.ParentId,[]);
    parents.get(el.ParentId).push(el)
   }
   const visit=(item,depth)=>{
    if(depth>65)throw Error('控件树超过本地深度限制');
    return {...item,Type:item._Type_,Items:(parents.get(item.Id)||[]).map(c=>visit(c,depth+1))}
   };
   return visit(items[0],0)
  }
  for(const item of data.formmeta.Items){
   // OperationStyle's model uses integer combo IDs. A string "0" disables the split-button branch.
   if(item._Type_==='BarItemAp'&&/^[012]$/.test(item.OperationStyle))item.OperationStyle=Number(item.OperationStyle);
   if(request.stretch&&item._Type_==='BillListAp'&&item.Grow==null&&item.Shrink==null){item.Grow=1;item.Shrink=1}
   if(item._Type_==='CardSelectorAp'&&item.ForeColor==='themeColor')item.ForeColor='#1961ac';
   if(item._Type_==='ImageAp'&&item.Key==='defaultimageap'&&report&&item.Id==='MZHX9jlvoI')item.ImageKey='/images/pc/emotion/bbmbqst.png'
  }
  actions.prepare(data);
  data.ui=tree(data.formmeta.Items);
  data.entitytree=tree(data.entitymeta?.Items);
  for(const item of data.formmeta.Items)item.Type=item._Type_;
  return data
 }
 function readPost(value){
  if(!value?.formmeta?.Items?.length)throw Error('本机设计器未返回表单，未改动草稿。');
  const out=clone(source);
  for(const part of ['formmeta','entitymeta']){
   if(!value[part]?.Items)continue;
   const items=clone(value[part].Items),base=new Map((source[part]?.Items||[]).map(t=>[t.Id,t]));
   for(const item of items){
    if(part==='formmeta'&&item.Type){
     if(!item._Type_)item._Type_=item.Type;
     if(!Object.hasOwn(base.get(item.Id)||{},'Type'))delete item.Type
    }
   }
   if(part==='formmeta')delete items[0].JSPlugins;
   out[part]={...source[part],Items:items}
  }
  out.localScript=actions.value();return out
 }
 function collect(){
  if(stopped||!active())return Promise.reject(Error('窗口已经切换'));
  if(pending)return pending.promise;
  const control=document.querySelector('#formdesigner + [data-btn-key="local_designer_collect"]');
  if(!control)return Promise.reject(Error('客户端尚未完成加载，当前编辑仍在此窗口。'));
  let resolve,reject;
  const promise=new Promise((ok,bad)=>{resolve=ok;reject=bad});
  pending={resolve,reject,promise};
  timer=setTimeout(()=>{pending=null;reject(Error('未收到原厂校验结果，当前编辑仍在此窗口。'))},5000);
  control.click();return promise
 }
 async function dispatch(win,params){
  if(!active()||win!==window)return [];
  const commands=[];
  for(const a of params){
   if(a.methodName==='loadData'){
    commands.push({a:'InvokeControlMethod',p:[{key,methodname:'open',args:[source.modelType,!mobile,openData()]}]});continue
   }
   if(a.key===saveId&&a.methodName==='click'&&pending){
    const job=pending;pending=null;clearTimeout(timer);
    try{
     latest=readPost(a.postData?.[0]?.[key]);
     job.resolve(clone(latest))
    }catch(e){job.reject(e)}
    continue
   }
   if(['getPropertyAlias','release','timerElapsed'].includes(a.methodName))continue;
   notice('此操作依赖平台服务，当前只保留本地设计。',true)
  }
  return commands
 }
 async function mounted(){
  const started=performance.now();let delayed=false;
  while(active()&&!stopped){
   const root=document.getElementById('ui-designer-root');
   if(root?.getBoundingClientRect().width&&document.querySelector('#formdesigner + [data-btn-key="local_designer_collect"]')){
    await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)));
    baseline=await collect();
    if(!active())return;
    actions.observe();owner.ready(baseline);if(delayed)notice('本机原厂模块已就绪');return
   }
   if(!delayed&&performance.now()-started>6500){
    delayed=true;notice('画布仍在加载，可继续等待或切换到组件模式。',true)
   }
   await new Promise(r=>setTimeout(r,60))
  }
 }
 window.toggleActions=actions.toggle;
 window.designService={input:()=>info,dispatch,script:actions.api,domain:source.modelType,message:(win,m,bad)=>notice(m,bad),
  resizeDeferred:()=>{},licenceUnavailable:()=>{}};
 window.nativeData=()=>latest&&clone(latest);
 window.collectDesign=collect;
 window.stopNative=()=>{stopped=true;actions.stop();toolbarObserver.disconnect();clearTimeout(timer);pending?.reject(Error('窗口已关闭'));pending=null};
 document.addEventListener('keydown',e=>{
  if(document.querySelector('#formdesigner .monaco-editor'))return;
  if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='s'&&active()){
   e.preventDefault();e.stopPropagation();document.activeElement?.blur();setTimeout(()=>{if(active())owner.commit()},0)
  }
 },true);
 document.addEventListener('click',e=>{
  const target=e.target.closest('[data-attribute-name="Rules"]');
  if(!target||!active()||!baseline||!e.target.closest('span,input,button'))return;
  const label=target.querySelector('label')?.textContent;
  if(!['界面规则','业务规则'].includes(label))return;
  const kind=label==='界面规则'?'ui':'biz';
  const root=source.formmeta.Items[0],entity=source.entitymeta?.Items?.[0];
  const targetName=target.getAttribute('data-design-key')||'';
  if(![root.Key,entity?.Key].some(v=>v&&targetName.includes(' '+v+'_Rules_')))return;
  e.preventDefault();e.stopPropagation();owner.rules(kind)
 },true);
 window.addEventListener('DOMContentLoaded',()=>mounted().catch(e=>notice(e.message,true)),{once:true});
})();
