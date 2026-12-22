const frame=document.querySelector('iframe');
let observer;
function fit(){
 const doc=frame.contentDocument;
 if(!doc||!doc.body||!doc.querySelector('main'))return;
 if(observer)observer.disconnect();
 function resize(){frame.style.height=Math.ceil(doc.body.getBoundingClientRect().height+36)+'px'}
 observer=new ResizeObserver(resize);
 observer.observe(doc.body);
 resize();
}
frame.addEventListener('load',fit);
if(frame.contentDocument?.readyState==='complete')fit();
