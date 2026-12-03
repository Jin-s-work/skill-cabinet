// Minimal handler execution contract, not browser keyboard/click acceptance.
const fs=require('fs'),vm=require('vm'),path=require('path');
for(const variant of ['a-schedule','b-reading']){
 const html=fs.readFileSync(path.join(__dirname,'../examples/d-event',variant,'index.html'),'utf8');
 const js=[...html.matchAll(/<script>([\s\S]*?)<\/script>/g)][0][1];let handler;
 const output={textContent:''};const document={addEventListener:(name,f)=>handler=f,getElementById:()=>output};
 vm.runInNewContext(js,{document});
 const b={dataset:{apply:'R6'},textContent:'대기 마감',getAttribute:()=> 'true'};
 handler({target:{closest:()=>b}});if(output.textContent)throw Error('closed handler changed output');
 b.dataset.apply='R2';b.textContent='대기 신청';b.getAttribute=()=>null;handler({target:{closest:()=>b}});
 if(!output.textContent.includes('대기 신청 선택됨'))throw Error('open handler missing output');
 console.log('PASS '+variant+' handler guard with stub DOM; browser input not_run');
}

// Reproduce the comment-only guard mutation and require executable rejection.
for(const variant of ['a-schedule','b-reading']){
 const html=fs.readFileSync(path.join(__dirname,'../examples/d-event',variant,'index.html'),'utf8');
 let js=[...html.matchAll(/<script>([\s\S]*?)<\/script>/g)][0][1];
 js=js.replace("if(!b||b.getAttribute('aria-disabled')==='true')return;", "if(!b)return;/* b.getAttribute('aria-disabled')==='true' */");
 let handler;const output={textContent:''};const document={addEventListener:(n,f)=>handler=f,getElementById:()=>output};
 vm.runInNewContext(js,{document});
 handler({target:{closest:()=>({dataset:{apply:'R6'},textContent:'대기 마감',getAttribute:()=> 'true'})}});
 if(!output.textContent)throw Error('guard mutation did not reproduce bypass');
 console.log('PASS '+variant+' comment-only guard mutation reproduces execution defect (negative control)');
}
