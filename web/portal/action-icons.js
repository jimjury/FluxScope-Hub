'use strict';
const actionSymbols={'delete': '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 10v7m4-7v7"/>', 'chart': '<path d="M4 4v16h16M7 14l4-5 4 3 5-7"/>', 'report': '<path d="M14 3H5v18h14V8l-5-5Zm0 0v5h5M12 10v7m-3-3 3 3 3-3"/>', 'info': '<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10v.1"/>', 'copy': '<rect x="8" y="8" width="12" height="13" rx="2"/><path d="M16 8V3H3v13h5"/>', 'recognize':'<path d="M4 7V4h3m10 0h3v3M4 17v3h3m10 0h3v-3M3 12h18"/>', 'grid':'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>', 'list':'<path d="M8 5h13M8 12h13M8 19h13M3 5h1M3 12h1M3 19h1"/>', 'refresh': '<path d="M20 9a8.5 8.5 0 1 0 .8 5M20 3v6h-6"/>', 'remove': '<path d="M6 12h12"/>', 'up': '<path d="m6 12 6-6 6 6M12 6v14"/>',"search":"<circle cx=\"10.5\" cy=\"10.5\" r=\"6.5\"/><path d=\"m16 16 5 5\"/>","files":"<path d=\"M15 2H6v16h14V7l-5-5Zm0 0v5h5M3 6v15h13\"/>","download":"<path d=\"M12 3v12m-4-4 4 4 4-4M4 16v5h16v-5\"/>","prev":"<path d=\"m15 6-6 6 6 6\"/>","next":"<path d=\"m9 6 6 6-6 6\"/>","plus":"<path d=\"M12 4v16M4 12h16\"/>","locate":"<circle cx=\"12\" cy=\"12\" r=\"7\"/><circle cx=\"12\" cy=\"12\" r=\"2\"/><path d=\"M12 1v4m0 14v4M1 12h4m14 0h4\"/>","expand":"<path d=\"M3 8V3h5m8 0h5v5M3 16v5h5m8 0h5v-5\"/>","collapse":"<path d=\"M3 8h5V3m8 0v5h5M3 16h5v5m8 0v-5h5\"/>","window":"<rect x=\"3\" y=\"9\" width=\"12\" height=\"12\" rx=\"1\"/><path d=\"M9 3h12v12M13 11l8-8\"/>","dock":"<rect x=\"3\" y=\"3\" width=\"18\" height=\"18\" rx=\"2\"/><path d=\"M14 3v18m-9-9h6m-3-3 3 3-3 3\"/>","move":"<path d=\"M12 2v20M2 12h20M9 5l3-3 3 3M9 19l3 3 3-3M5 9l-3 3 3 3m14-6 3 3-3 3\"/>","sun":"<circle cx=\"12\" cy=\"12\" r=\"4\"/><path d=\"M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5\"/>","moon":"<path d=\"M20.5 13A9 9 0 0 1 11 3.5 9 9 0 1 0 20.5 13Z\"/>","image":"<rect x=\"3\" y=\"3\" width=\"18\" height=\"18\" rx=\"2\"/><circle cx=\"8\" cy=\"8\" r=\"1\"/><path d=\"m3 17 5-5 4 4 3-3M18 10v8m-3-3 3 3 3-3\"/>","folder":"<path d=\"M3 9V5h6l2 3h10v3M3 9h18l-4 11H2L3 9Z\"/>","eye":"<path d=\"M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z\"/><circle cx=\"12\" cy=\"12\" r=\"3\"/>","eyeOff":"<path d=\"m3 3 18 18M10 5a12 12 0 0 1 12 7 18 18 0 0 1-4 5M6 6a18 18 0 0 0-4 6s4 7 10 7a12 12 0 0 0 5-1\"/>","eject":"<path d=\"m12 3 8 11H4l8-11ZM4 18h16v3H4z\"/>","undo":"<path d=\"M3 10a9 9 0 1 1 1 9M3 3v7h7\"/>","broom":"<path d=\"m17 3-7 10M6 11l9 6-5 5-8-5 4-6Zm-1 6 3 2m0-5 5 3\"/>","columns":"<rect x=\"3\" y=\"4\" width=\"18\" height=\"16\" rx=\"2\"/><path d=\"M10 4v16m5-16v16\"/>","unpin":"<path d=\"m3 3 18 18M8 8l-4 4 8 3 3 5 2-3M15 4l5 5-4 3M4 20l5-5\"/>","check":"<path d=\"m5 12 4 4 10-10\"/>","save":"<path d=\"M4 3h13l4 4v14H3V3h1Zm3 0v6h10V3M7 21v-8h10v8\"/>"};
function actionIconMarkup(kind){
 if(!actionSymbols[kind])throw Error('Unknown action icon: '+kind);
 return '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">'+actionSymbols[kind]+'</svg>';
}
function setActionIcon(element,kind,label,visible=''){
 if(!element)return element;
 element.classList.toggle('symbol-button',!visible);element.classList.toggle('icon-label-button',!!visible);
 element.classList.toggle('symbol-refresh',kind==='refresh'&&!visible);element.dataset.actionIcon=kind;
 element.setAttribute('aria-label',label);element.title=label;element.innerHTML=actionIconMarkup(kind);
 if(visible){const span=document.createElement('span');span.textContent=visible;element.append(span)}
 return element;
}
function symbolButton(id,label,kind){
 const button=document.createElement('button');button.type='button';if(id)button.id=id;
 return setActionIcon(button,kind,label);
}

// Shared modal close control; callers keep their existing close/cancel action.
function dialogCloseButton(id,label='关闭'){
 const button=document.createElement('button');button.type='button';button.className='dialog-close';
 if(id)button.id=id;button.setAttribute('aria-label',label);button.title=label;
 button.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="m6 6 12 12M18 6 6 18"/></svg>';return button;
}

// Pointer feedback and keyboard focus are distinct presentation states.
(()=>{if(window.fluxInputModalityInstalled)return;window.fluxInputModalityInstalled=true;
 document.addEventListener('pointerdown',()=>document.documentElement.dataset.inputModality='pointer',true);
 document.addEventListener('keydown',e=>{if(['Tab','ArrowUp','ArrowDown','ArrowLeft','ArrowRight','Home','End'].includes(e.key))document.documentElement.dataset.inputModality='keyboard'},true);
})();
