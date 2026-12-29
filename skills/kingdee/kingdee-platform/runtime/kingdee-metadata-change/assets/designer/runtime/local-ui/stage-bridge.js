// In-memory form service for one iframe. Never send business actions, identity or files to a real server.
(()=>{
 'use strict';
 const parentHost=window.designService||(parent!==window&&parent.cosmicStage),info=parentHost?.input(window);
 const response=(data,code=200)=>new Response(JSON.stringify(data),{status:code,headers:{'Content-Type':'application/json; charset=UTF-8','Cache-Control':'no-store'}});
 const fetchAsset=window.fetch.bind(window);
 const message=(text,bad=false)=>parentHost?.message(window,text,bad);
 function urlOf(req){return new URL(typeof req==='string'?req:req.url||req,location.href)}
 window.fetch=async(req,init={})=>{
  const {origin,pathname:path}=urlOf(req);
  if(origin!==location.origin||!info)return response({},403);
  if(path.startsWith('/public/')&&(init.method||'GET')==='GET')return fetchAsset(req,init);
  switch(path){
   case '/getUserLanguage.do':return response({language:'zh_CN'});
   case '/portal/getSystemParam.do':return response({});
   case '/metadata/loadPageJsScript.do':
   case '/metadata/savePageJsScript.do':
    if(!parentHost.script)return response({},503);
    return response(parentHost.script(path,init.body));
   case '/metadata/getDomainModel.do':{
    const model=urlOf(req).searchParams.get('modelType');
    if(!model||model!==parentHost?.domain||!/^[A-Za-z0-9]+Model$/.test(model))return response({},403);
    return fetchAsset('/native-designer6/native-meta-'+model+'.json')
   }
   case '/form/getConfig.do':return response(info.config);
   case '/form/getMetadata.do':return response(info.client);
   case '/form/batchInvokeAction.do':
    try{
     const body=typeof init.body==='string'?init.body:init.body?.toString();
     const params=JSON.parse(new URLSearchParams(body).get('params'));
     if(!Array.isArray(params)||params.length>100)throw Error('请求格式');
     const result=await parentHost.dispatch(window,params);
     if(!Array.isArray(result))throw Error('预览已切换');
     return response(result)
    }catch(e){message('本机未完成这次交互，请核对执行记录。',true);return response({},422)}
   case '/kapi/app/base/getPreSalesChatURL':
   case '/kapi/app/base/getLadingURL':
    // Optional portal links must stay unavailable and must not override the form's load status.
    parentHost.portalUnavailable?.(window,path);
    return response({},503);
   case '/license/validateLicDate.do':
    // This offline host cannot provide an account or a licence result.
    parentHost.licenceUnavailable(window);return response({},503);
   default:message('此操作需要平台服务，本机未发起远程请求。',true);return response({},503)
  }
 };
 if(!info)return;
 // The grid bundle passes the undefined return of its synchronous registration to the timer.
 // Preserve timing for callable handlers. CSP still disallows dynamic code.
 const schedule=window.setTimeout.bind(window);
 window.setTimeout=(handler,ms,...args)=>schedule(handler===undefined?()=>{}:handler,ms,...args);
 // The first ResizeObserver callback can occur inside React's suspended, zero-size toolbar.
 // Start the toolbar observer on the first laid-out frame. Later hide/show events must still reach it.
 if(info.client.items?.some(x=>x.id==='_local_list_')&&window.ResizeObserver){
  window.ResizeObserver=class extends ResizeObserver{
   constructor(callback){
    const seen=new WeakSet();
    super((entries,observer)=>{
     const ready=entries.filter(({target,contentRect})=>{
      if(!seen.has(target)&&!contentRect.width&&!contentRect.height&&target.classList?.contains('kd-cq-toolbar'))return false;
      seen.add(target);return true
     });
     if(ready.length)callback.call(observer,ready,observer)
    })
   }
  }
 }
 window.addEventListener('error',e=>{
  // Chromium may defer a ResizeObserver cycle during the first layout. Keep it in diagnostics.
  if(e.message?.startsWith('ResizeObserver loop')){parentHost.resizeDeferred(window);return}
  message('客户端加载或处理异常，请核对这份布局。',true)
 });
 window.addEventListener('unhandledrejection',()=>message('当前客户端动作未能完成，请核对这份布局。',true));
})();
