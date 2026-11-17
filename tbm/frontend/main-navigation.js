/* Integration adapter owned by TBM: no assessment API/data interception. */
'use strict';
(function(){
 function target(value){try{const u=new URL(value,location.href);return u.origin===location.origin&&/^\/tbm\/?$/.test(u.pathname)?'/tbm/'+u.search+u.hash:null;}catch{return null;}}
 document.addEventListener('click',event=>{
  const a=event.target.closest?.('a[href]');
  if(!a||event.defaultPrevented||event.button!==0||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey||a.download||(a.target&&a.target!=='_self'))return;
  const next=target(a.href);if(next){event.preventDefault();event.stopImmediatePropagation();location.assign(next);}
 },true);
 const push=history.pushState.bind(history);
 history.pushState=function(state,title,url){const next=url&&target(url);if(next){location.assign(next);return;}return push(state,title,url);};
 addEventListener('popstate',()=>{const next=target(location.href);if(next)location.replace(next);});
})();
