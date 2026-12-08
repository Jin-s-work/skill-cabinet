'use strict';
// Restore only a link used to leave this exact home history entry and acknowledged
// by its destination. Direct, external and reload entries never request focus.
(()=>{const key='whet-return-focus-v1';
 document.addEventListener('click',event=>{const a=event.target.closest?.('a[data-whet-return]');if(!a||event.defaultPrevented||event.button>0||!a.id)return;try{const token=crypto.randomUUID();history.replaceState({...history.state,whetReturnToken:token},'');sessionStorage.setItem(key,JSON.stringify({token,home:location.href,target:a.href,id:a.id,at:Date.now(),arrived:false}));}catch{}});
 window.addEventListener('pageshow',event=>{const navigation=performance.getEntriesByType('navigation')[0];if(!event.persisted&&navigation?.type!=='back_forward')return;try{const r=JSON.parse(sessionStorage.getItem(key)||'null');if(!r||!r.token||history.state?.whetReturnToken!==r.token||!r.arrived||r.home!==location.href||Date.now()-r.at<0||Date.now()-r.at>3600000)return;const a=document.getElementById(r.id);if(!a||a.href!==r.target)return;a.focus({preventScroll:true});a.scrollIntoView({block:'nearest'});}catch{}});
})();
