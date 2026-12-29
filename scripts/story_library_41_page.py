"""Offline .41 library markup and the original decorative woodcut masthead."""

PAGE = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; media-src file:; img-src data:; form-action 'none'; base-uri 'none'; connect-src 'none'">
<title>Story library · Recovered Homes</title>
<style>
:root{
  --paper:#f5f3eb; --white:#fffef9; --ink:#193e38; --muted:#596c65; --faint:#dcded3;
  --sage:#e2ebe0; --green:#184f44; --gold:#ffcd80; --rust:#ad4824;
  --serif:Georgia,"Times New Roman",serif; --mono:Consolas,"Courier New",monospace;
  color-scheme:light; font:16px/1.45 "Segoe UI",system-ui,sans-serif; color:var(--ink); background:var(--paper)
}
*{box-sizing:border-box}
body,h1,h2,h3,p,ol{margin:0}
button,select,input{font:inherit;color:inherit;min-width:0}
button{cursor:pointer;border:none;background:none;padding:0;display:inline-flex;align-items:center;justify-content:center;gap:8px}
button:disabled{opacity:.4;cursor:default}
a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible,[tabindex]:focus-visible{outline:3px solid #d98443;outline-offset:2px}
button,input,select{touch-action:manipulation}
button:hover:not(:disabled){color:var(--rust)}
svg{display:block}
.ico{width:19px;height:19px;flex:none;fill:none;stroke:currentColor;stroke-linecap:round;stroke-linejoin:round;stroke-width:1.8}
[hidden]{display:none!important}
h1,h2,h3{font:normal 30px/1.13 var(--serif);letter-spacing:-.035em;text-wrap:balance}
.wrap{max-width:1630px;margin:0 auto;padding:0 clamp(14px,3.6vw,64px)}
.flex,.pair{display:flex;align-items:center;gap:10px}
.pair{justify-content:space-between}
.mono{font:14px var(--mono);font-variant-numeric:tabular-nums}
.eyebrow{font-size:11px;font-weight:650;text-transform:uppercase;letter-spacing:.155em}
.muted{color:var(--muted)}
header{border-bottom:1px solid #d3d6c9}
header .wrap{height:80px}
.brand{gap:12px;white-space:nowrap;font:normal 28px var(--serif);letter-spacing:-1.1px}
#mark{width:42px;height:42px}
.collection{color:var(--muted);border-left:1px solid #c8ccc0;padding-left:20px;margin-left:11px;letter-spacing:.11em}
.btn{border-radius:24px;min-height:40px;padding:8px 15px;font-size:14px;font-weight:600;white-space:nowrap;border:1px solid var(--faint)}
.btn.strong{background:var(--ink);color:white;border-color:transparent}
.btn.strong:not(:disabled):hover{background:#2b5e53;color:white}
.count{font:600 12px "Segoe UI",sans-serif;background:#ffffff28;padding:2px 7px;border-radius:16px}
#saved{border-color:transparent}
#saved[aria-pressed=true]{background:#e6dac9;color:#733c25}
#saved .count{background:#dee3d7}
[aria-pressed=true] .bookmark{fill:currentColor}
main.wrap{display:grid;grid-template-columns:clamp(335px,30vw,445px) minmax(0,1fr);gap:clamp(18px,2vw,36px);padding-top:25px;padding-bottom:24px;height:calc(100dvh - 81px);min-height:690px}
.panel{border:1px solid var(--faint);background:var(--white);border-radius:18px;box-shadow:0 3px 9px #2a3c271f,0 1px 2px #2a3c2705;overflow:hidden;min-height:0;min-width:0}
#catalog,.reader,.detail,.cues{display:flex;flex-direction:column;min-height:0}
.catalog-head{padding:22px 21px 14px;border-bottom:1px solid var(--faint)}
.catalog-head h1{font-size:29px}
.tally{font-size:13px;color:var(--muted);font-variant-numeric:tabular-nums}
.search{position:relative;display:flex;align-items:center;gap:10px;border:1px solid #ced4c8;background:#fff;border-radius:10px;padding:0 12px;height:43px;margin:18px 0 10px;color:var(--muted)}
.search:focus-within{outline:2px solid #56856e;outline-offset:1px}
.search input{flex:1;border:none;background:none;font-size:14px;color:var(--ink);outline:none}
.search input::placeholder{color:#62746e}
.filters{gap:9px}
select{padding:7px 9px;font-size:13px;border-radius:8px;border:1px solid #d5d9ce;background:var(--white);cursor:pointer;min-height:36px}
.filters select{flex:1;width:0}
.filters select.active{background:var(--sage);border-color:#91ae9d}
.scroll{overflow-y:auto;scrollbar-color:#bbc8bd transparent;scrollbar-width:thin;overscroll-behavior:contain;min-height:0}
#results{flex:1}
.item{display:flex;align-items:center;border-bottom:1px solid #e7e7dd;padding:0 12px 0 16px;gap:4px;border-left:4px solid transparent}
.item.active{background:#e5eee5;border-left-color:var(--green)}
.item:hover:not(.active),.cue:hover{background:#f2f4ec}
.item-open{flex:1;min-width:0;text-align:left;gap:12px;justify-content:flex-start;padding:15px 0}
.number{font:13px var(--mono);color:#73837d;width:26px;display:flex;justify-content:center;flex:none}
.number .ico{color:var(--green);width:22px;height:24px}
.item-copy{min-width:0;flex:1}
.item-title{font:normal 18px/1.2 var(--serif);letter-spacing:-.35px;display:block}
.item.active .item-title{font-weight:600}
.item-sub{display:flex;gap:7px;font-size:12.5px;color:var(--muted);margin-top:6px;align-items:center}
.item-sub .mono{font-size:12px}
.ellipsis{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.match{display:block;margin-top:6px;font-size:13px;color:#495f58}
mark{background:#ffe1aa;color:#6b3617;border-radius:3px}
.icon-btn{width:32px;height:34px;flex:none;color:#6f8179;border-radius:8px}
.icon-btn:hover{background:#e3e7dc}
.icon-btn[aria-pressed=true]{color:#a64e28}
.catalog-foot{padding:12px 20px;font-size:12px;color:var(--muted);border-top:1px solid var(--faint)}
.empty{padding:30px 22px;line-height:1.6;font-size:14px;color:var(--muted)}
.empty .btn{margin-top:16px;color:var(--green)}
#filterbar{font-size:13px;border-bottom:1px solid var(--faint);padding:8px 20px;background:#f4f4ea}
.link{font-weight:600;font-size:13px;text-decoration:underline;text-underline-offset:3px}
.reader{gap:20px;min-width:0}
#run-line{background:#f9e5bf;color:#533913;padding:7px 4%;font-size:13px}
.cover{background:#123c36;color:#fff7e6;border-radius:20px;position:relative;isolation:isolate;overflow:hidden;flex:none;box-shadow:0 3px 12px #17292122}
.landscape{position:absolute;right:0;top:0;width:100%;height:calc(100% - 73px);z-index:-2}
.cover:before{content:"";position:absolute;inset:0;background:linear-gradient(90deg,#113c36 0%,#113c36ea 26%,#113c36a8 43%,transparent 76%),linear-gradient(transparent 34%,#113c361f 45%,#113c36 78%);z-index:-1}
.identity{position:relative;padding:clamp(20px,2vw,32px) 4% 20px;min-height:clamp(185px,24vh,264px);display:flex;flex-direction:column;justify-content:center;align-items:flex-start}
.meta{color:var(--gold);gap:12px;font-size:12px}
#location{color:#f1f4e4;gap:5px;max-width:60%}
#location .ico{width:15px;height:16px}
#place{letter-spacing:.04em;text-transform:none;font-size:13px;font-weight:500}
#title{font-size:clamp(32px,3.25vw,58px);max-width:73%;line-height:1.03;margin:13px 0 16px;text-shadow:0 2px 12px #10352c73;overflow-wrap:anywhere}
#tags{gap:8px;flex-wrap:wrap}
.tag{font-size:12px;line-height:1.4;color:#fff7e6;border-radius:20px;padding:4px 11px;background:#25493fb3;border:1px solid #c5e0c36e}
button.tag:hover:not(:disabled){color:var(--gold);border-color:var(--gold)}
.cover-actions{position:absolute;right:3%;top:20px;gap:6px}
.action{background:#113c36db;border:1px solid #e3f2d956;color:#fffdf0;font-size:13px;min-height:37px;padding:7px 12px;backdrop-filter:blur(6px)}
.cover button:not(:disabled):hover{color:var(--gold)}
.action[aria-pressed=true]{background:#ffe7b8;color:var(--ink)}
.action[aria-pressed=true]:hover:not(:disabled){color:#743219}
.action:disabled{opacity:1;background:#453d31ed}
.deck{padding:0 4% 21px}
.transport{gap:14px}
.transport .ico{width:21px;height:21px}
#play{background:var(--gold);color:#112f29;border-radius:50%;height:54px;width:54px;flex:none}
#play:hover:not(:disabled){color:#113c36;background:#ffe2ad}
#play .ico{width:25px;height:25px}
#play,#play svg{transition:transform .15s}
#play:active{transform:scale(.96)}
.wave{flex:1;position:relative;height:54px;min-width:40px;touch-action:pan-y}
.wave svg,.wave input{width:100%;height:100%;position:absolute;inset:0;cursor:pointer;margin:0}
.wave input{opacity:0}
.wave:focus-within{outline:2px solid var(--gold);outline-offset:4px}
#elapsed{color:#faf9ed}
#length{color:#c2d2c6}
.listen{gap:7px}
.transport .mono{font-size:13px}
.subcontrols{border-top:1px solid #ffffff30;margin-top:16px;padding-top:15px;color:#d0dfd6}
.segment{border-radius:24px;padding:3px;background:#082b26a6;gap:0;min-width:0}
.segment button{font-size:13px;white-space:nowrap;padding:6px 14px;border-radius:20px;font-weight:550}
.segment button[aria-pressed=true]{background:#fff4db;color:#123c36}
.segment button[aria-pressed=true]:hover:not(:disabled){color:var(--ink)}
.sound{gap:7px}
#volume{width:82px;accent-color:#fbf5dc;cursor:pointer}
#message{background:#ffe9c5;color:#6b2713;padding:8px 16px;font-size:14px}
.detail{flex:1;min-height:260px;display:grid;grid-template-columns:1.14fr 1fr;overflow:hidden}
.cues{min-width:0}
.prompts{border-left:1px solid var(--faint);background:#fbfbf3}
.section-head{padding:18px 21px 14px}
.section-head h3,.section-head h2{font-size:23px}
.section-head .ico{width:18px;height:18px}
#follow{font-size:12px;color:var(--muted);gap:6px}
#follow[aria-pressed=true]{color:var(--green)}
#follow:before{content:"";background:#d2d8d1;border:1px solid #bcc6bb;width:26px;height:15px;border-radius:20px;box-sizing:border-box;background-image:radial-gradient(circle at 7px center,white 5px,transparent 5.6px)}
#follow[aria-pressed=true]:before{background:radial-gradient(circle at 18px center,#fff 5px,transparent 5.6px),var(--green);border-color:var(--green)}
#transcript{padding:0 12px 14px}
.cue{border-radius:10px;width:100%;padding:10px 12px;display:flex;align-items:baseline;justify-content:flex-start;text-align:left;gap:13px;color:#425854;font:17px/1.5 var(--serif)}
.cue .mono{font-size:12px;color:var(--muted);flex:none}
.cue[aria-current=true]{color:#174b40;background:#deebe1;box-shadow:inset 3px 0 #31755f}
.cue[aria-current=true] .mono{color:var(--green);font-weight:600}
#path{background:#e8ece2;gap:0;margin:0 20px 15px;align-self:flex-start}
#path button{font-size:12.5px;padding:6px 13px;color:#415c51}
#path button[aria-pressed=true]{color:#fffdf5;background:var(--green)}
#path button:hover:not([aria-pressed=true]){color:var(--rust)}
.prompt-body{padding:0 22px 20px;flex:1;overflow-wrap:anywhere}
#prompt{font-size:15px;line-height:1.63;white-space:pre-line;color:#324d44}
#scene-counter{font-size:12px}
#scene-nav{gap:2px}
#scene-nav button{width:27px;height:28px;color:var(--ink)}
#scene-times{margin-bottom:10px;gap:8px;color:#476859;font-size:13px}
#scene-times button{font:12.5px var(--mono);color:var(--green)}
#scene-times .ico{width:14px;height:14px}
#held{color:var(--rust);font-size:12px}
#scenes{gap:4px;min-height:15px;margin:0 21px 8px}
#scenes button{height:15px;flex:1}
#scenes button:before{content:"";width:100%;height:4px;border-radius:4px;background:#d4dccf}
#scenes button[aria-current=true]:before{background:#31735f}
#scenes button:hover:before{background:#d18049}
dialog{margin:0 0 0 auto;position:fixed;inset:0;height:100dvh;max-height:100dvh;width:min(520px,100%);max-width:100%;border:0;background:var(--white);color:var(--ink);padding:0;box-shadow:-18px 0 80px #162d2333}
dialog[open]{display:flex;flex-direction:column}
dialog::backdrop{background:#08292177;backdrop-filter:blur(3px)}
.drawer-head,.drawer-foot{padding:24px;border-bottom:1px solid var(--faint)}
.drawer-head h2{font-size:32px}
.drawer-head input{background:var(--white);width:100%;padding:10px 14px;border:1px solid #bbc7bb;border-radius:9px;margin:18px 0 10px}
.drawer-foot{border-top:1px solid var(--faint);border-bottom:0}
.drawer-foot p,.drawer-head p{font-size:14px;line-height:1.6;margin:8px 0}
#queue{flex:1}
.queue-row{padding:16px 18px;border-bottom:1px solid var(--faint);gap:6px}
.queue-row .item-open{padding:0;justify-content:flex-start}
.queue-row .item-title{font-size:17px}
.queue-row .icon-btn{width:27px}
.queue-row.active{background:var(--sage)}
.drawer-foot .flex{flex-wrap:wrap;margin-top:15px}
#notice{color:#823d21}
#curator{margin:auto;width:min(850px,94vw);height:min(620px,94dvh);border-radius:18px;box-shadow:0 22px 70px #072a2455}
#curator h2{font-size:33px}
.mix-head,.mix-foot{padding:18px 24px;flex:none}
.mix-head{border-bottom:1px solid var(--faint)}
.mix-head .eyebrow{color:var(--rust);margin-bottom:5px}
.mix-body{display:grid;grid-template-columns:310px minmax(0,1fr);min-height:0;flex:1}
.mix-controls{padding:22px 24px;background:var(--paper)}
.mix-controls label{display:block;font-size:14px;font-weight:600}
.mix-controls select,.mix-controls input[type=number]{background:var(--white);width:100%;border-radius:8px;
  border:1px solid #b7c5b7;padding:8px 10px;font-size:15px;margin-top:5px;min-height:40px}
.mix-controls .mix-check{display:flex;gap:8px;margin:10px 0 18px;font-weight:400;align-items:flex-start}
.mix-check input{accent-color:var(--green);width:16px;height:16px;margin:3px 0;flex:none}
#length-options{margin:8px 0 18px;gap:6px}
#length-options button{background:var(--white);border:1px solid var(--faint);border-radius:9px;flex:1;
  font:14px var(--mono);padding:7px 0}
#length-options button[aria-pressed=true]{background:var(--green);color:white}
#another{height:40px;flex:none;margin-top:5px}
.mix-controls p,.mix-foot p,#recipe-label{font-size:13px;color:var(--muted)}
.mix-controls p{margin-top:14px}
.mix-preview{display:flex;flex-direction:column;min-height:0}
.mix-summary{padding:16px 22px;border-bottom:1px solid var(--faint);background:var(--sage)}
#mix-total{font:23px var(--serif);letter-spacing:-.5px}
#mix-detail{font-size:13px;margin-top:5px}
#mix-list{padding:0 20px;list-style:none}
#mix-list li{padding:12px 0;border-bottom:1px solid var(--faint);align-items:baseline}
#mix-list .item-title{white-space:normal;font-size:17px}
#mix-list .mono{font-size:13px}
.mix-foot{border-top:1px solid var(--faint)}
.mix-foot .btn{flex:none}
.mix-foot p{max-width:57%}
#curate .ico{width:17px}
@media(max-width:720px){
  .mix-body{display:block;overflow-y:auto}
  .mix-head,.mix-controls,.mix-foot{padding:14px 16px}
  .mix-foot{flex-wrap:wrap}
  .mix-foot p{max-width:100%}
  #curator h2{font-size:27px}
  #mix-list .item-sub{flex-wrap:wrap}
}
#toast{position:fixed;bottom:24px;left:50%;transform:translateX(-50%);max-width:min(90vw,680px);padding:11px 20px;border-radius:16px;background:#0f3c34;color:white;box-shadow:0 5px 15px #0002;z-index:3;font-size:14px}
#browse{display:none}
@media(min-width:1580px){
  #title{max-width:72%;font-size:54px}
  .cue{font-size:19px}
  #prompt{font-size:17px}
}
@media(max-width:1200px){
  .wrap{padding-inline:22px}
  main.wrap{grid-template-columns:320px minmax(0,1fr);gap:18px}
  #title{font-size:37px;max-width:79%}
  .catalog-head{padding-inline:16px}
  .item-open{gap:9px}
  .item{padding-inline:9px}
  .item-title{font-size:17px}
  .section-head{padding:15px 16px 10px}
  .section-head h3{font-size:21px}
  .transport{gap:10px}
  .cue{font-size:16px;padding:9px;gap:9px}
  .prompt-body{padding-inline:16px}
  #scenes,#path{margin-inline:16px}
  #path button{padding:6px 10px}
  #volume{width:62px}
  .collection{display:none}
}
@media(max-width:1050px) and (min-width:901px){
  main.wrap{grid-template-columns:302px minmax(0,1fr)}
  .detail{grid-template-columns:1fr 1fr}
  #path button{padding-inline:7px}
  .subcontrols>.eyebrow{display:none}
  .play-label{display:none}
  .transport .ico{width:18px}
  #play{width:45px;height:45px}
}
@media(max-width:900px){
  header .wrap{height:66px}
  .brand{font-size:23px;gap:7px}
  #mark{width:34px;height:34px}
  .wrap{padding-inline:14px}
  main.wrap{display:flex;flex-direction:column;padding-block:14px;gap:14px;height:auto;min-height:0}
  .reader{gap:14px}
  #catalog{max-height:min(50vh,460px);min-height:240px;order:1}
  .catalog-head{padding:14px 16px}
  .catalog-head h1{font-size:24px}
  .search{margin-top:12px}
  .detail{flex:none;height:clamp(320px,44vh,560px)}
  .btn{font-size:13px;padding:7px 12px;min-height:36px}
  #browse{display:inline-flex}
  header .flex{gap:6px}
  #catalog:focus{outline:none}
}
@media(max-width:665px){
  header .btn{padding:7px;gap:4px}
  #mark{width:29px;height:29px}
  .brand{font-size:21px}
  .play-label,.nav-label,.subcontrols>.eyebrow{display:none}
  .cover,.panel{border-radius:14px}
  .cover:before{background:linear-gradient(90deg,#113c36f5 0%,#113c36a8 46%,transparent 95%),linear-gradient(transparent 0%,#113c3699 43%,#113c36 69%)}
  .landscape{height:65%}
  .identity{padding:16px 5%;min-height:181px;justify-content:flex-start}
  .cover-actions{top:11px;right:4%}
  .meta{min-height:30px;gap:8px;font-size:11px;width:calc(100% - 50px)}
  #location{max-width:54%}
  #title{font-size:clamp(28px,7vw,38px);max-width:95%;margin:15px 0}
  #tags{gap:5px}
  .tag{font-size:11px;padding:3px 7px}
  .deck{padding:0 5% 14px}
  .transport{gap:8px}
  .transport .mono{font-size:11px}
  .transport .ico{width:16px}
  #play{width:40px;height:40px}
  .wave{height:38px}
  .segment button{font-size:12px;padding:6px 10px}
  #volume{display:none}
  .subcontrols{margin-top:13px;padding-top:12px;gap:2px}
  .detail{display:flex;height:auto;overflow:visible}
  .prompts{border:0;border-top:1px solid var(--faint)}
  #transcript{max-height:230px}
  #results{min-height:120px}
  #catalog{min-height:330px;max-height:64vh}
  #path button{padding-inline:15px}
}
@media(max-height:800px) and (min-width:901px){
  header .wrap{height:66px}
  main.wrap{height:calc(100dvh - 67px);min-height:604px;padding-block:16px}
  .identity{min-height:168px;padding-block:17px}
  #title{font-size:clamp(31px,3vw,44px);margin:10px 0}
  .deck{padding-bottom:14px}
  .reader{gap:16px}
  .subcontrols{margin-top:11px;padding-top:11px}
  .section-head{padding-block:12px 8px}
  #path{margin-bottom:6px}
}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
</style>
</head>
<body>
<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" style="position:absolute" aria-hidden="true">
<defs>
  <symbol id="i-mark" viewBox="0 0 24 24"><path d="M6 4a1 1 0 011-1h10a1 1 0 011 1v17l-6-4-6 4Z"/></symbol>
  <symbol id="i-list" viewBox="0 0 24 24"><path d="M3 5h17M3 11h10M3 17h8"/><path d="M16 13l6 4-6 4Z" fill="currentColor" stroke-width="1"/></symbol>
  <symbol id="i-add" viewBox="0 0 24 24"><path d="M4 12h16M12 4v16"/></symbol>
  <symbol id="i-close" viewBox="0 0 24 24"><path d="M5 5l14 14M5 19L19 5"/></symbol>
  <symbol id="i-tick" viewBox="0 0 24 24"><path d="M4 13l5 5 11-12"/></symbol>
  <symbol id="i-search" viewBox="0 0 24 24"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></symbol>
  <symbol id="i-wave" viewBox="0 0 24 24"><path d="M3 10v4m4-8v12m5-15v18m5-14v10m4-7v4" stroke-width="2.3"/></symbol>
  <symbol id="i-pin" viewBox="0 0 24 24"><path d="M5 10a7 7 0 1 1 14 0c0 5-7 12-7 12S5 15 5 10Z"/><circle cx="12" cy="10" r="2.4"/></symbol>
  <symbol id="i-left" viewBox="0 0 24 24"><path d="M15 5l-7 7 7 7"/></symbol>
  <symbol id="i-right" viewBox="0 0 24 24"><path d="M9 5l7 7-7 7"/></symbol>
  <symbol id="i-up" viewBox="0 0 24 24"><path d="M5 15l7-7 7 7"/></symbol>
  <symbol id="i-down" viewBox="0 0 24 24"><path d="M5 9l7 7 7-7"/></symbol>
  <symbol id="i-play" viewBox="0 0 24 24"><path d="M7 4.5v15l12-7.5Z" fill="currentColor"/></symbol>
  <symbol id="i-pause" viewBox="0 0 24 24"><path d="M8 5v14M16 5v14" stroke-width="4.2"/></symbol>
  <symbol id="i-prev" viewBox="0 0 24 24"><path d="M5 5v14"/><path d="M18 5v14l-10-7Z" fill="currentColor"/></symbol>
  <symbol id="i-next" viewBox="0 0 24 24"><path d="M19 5v14"/><path d="M6 5v14l10-7Z" fill="currentColor"/></symbol>
  <symbol id="i-audio" viewBox="0 0 24 24"><path d="M3 9h4l6-5v16l-6-5H3Zm14-.7q3 3.7 0 7.4M20 5q5 7 0 14"/></symbol>
  <symbol id="i-muted" viewBox="0 0 24 24"><path d="M3 9h4l6-5v16l-6-5H3Zm14 1 5 5m0-5-5 5"/></symbol>
  <symbol id="i-save" viewBox="0 0 24 24"><path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5"/></symbol>
</defs>
</svg>
<header>
  <div class="wrap pair">
    <div class="brand flex">
      <svg id="mark" viewBox="0 0 44 44" aria-hidden="true" fill="none" stroke="#1f5446" stroke-width="3.2" stroke-linecap="round">
        <path d="M4 28V18L22 4l18 14v10M10 34V21l12-9 12 9v13M16 38V24l6-4 6 4v14"/>
        <path d="M22 28v10" stroke="#c97341"/>
      </svg>
      Recovered Homes<span class="eyebrow collection">December 2013 archive</span>
    </div>
    <nav class="flex" aria-label="Library tools">
      <button class="btn" id="browse" aria-label="Browse stories"><svg class="ico"><use href="#i-search"/></svg><span class="nav-label">Browse</span></button>
      <button class="btn" id="saved" aria-label="Show bookmarks" aria-pressed="false"><svg class="ico bookmark"><use href="#i-mark"/></svg><span class="nav-label">Bookmarks</span><span id="saved-count" class="count">0</span></button>
      <button class="btn" id="curate" aria-label="Curate a playlist" title="Curate a playlist"><svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h3c6 0 6 12 12 12h3m-3-3 3 3-3 3M3 18h3c2 0 3-1 4-3m4-6c1-2 2-3 4-3h3m-3-3 3 3-3 3"/></svg><span class="nav-label">Curate</span></button>
      <button class="btn strong" id="playlist" aria-label="My playlist"><svg class="ico"><use href="#i-list"/></svg><span class="nav-label">My playlist</span><span id="set-count" class="count">0</span></button>
    </nav>
  </div>
</header>
<main class="wrap">
  <section class="panel" id="catalog" tabindex="-1" aria-labelledby="library-label">
    <div class="catalog-head">
      <div class="pair"><h1 id="library-label">Story library</h1><span class="tally" id="count" role="status"></span></div>
      <label class="search"><svg class="ico"><use href="#i-search"/></svg><input type="search" id="search" autocomplete="off" spellcheck="false" aria-label="Search titles, transcripts, places and themes" placeholder="Search stories and transcripts…"></label>
      <div class="flex filters">
        <select id="theme" aria-label="Filter by theme"><option value="">All themes</option></select>
        <select id="places" aria-label="Filter by location"><option value="">All places</option></select>
      </div>
    </div>
    <div class="pair" id="filterbar" hidden><span id="filtername"></span><button class="link" id="reset">Clear filters</button></div>
    <div class="scroll" id="results" aria-label="Stories"></div>
    <div class="pair catalog-foot"><span id="library-runtime"></span><span>Private library · .41</span></div>
  </section>
  <section class="reader" aria-label="Listen and explore">
    <div class="cover">
      <svg class="landscape" viewBox="0 0 900 300" preserveAspectRatio="xMaxYMid slice" aria-hidden="true">
        <defs>
          <linearGradient id="sky" x2=".4" y2="1">
            <stop stop-color="#6d9387"/><stop offset=".36" stop-color="#abc0a5"/><stop offset=".68" stop-color="#f1cea0"/><stop offset="1" stop-color="#fac884"/>
          </linearGradient>
          <pattern id="hatch" width="3" height="3" patternUnits="userSpaceOnUse" patternTransform="rotate(42)">
            <path d="M1 0V4" stroke="#f3deac" stroke-width=".65" opacity=".7"/>
          </pattern>
          <pattern id="sunlines" width="3" height="3" patternUnits="userSpaceOnUse">
            <path d="M0 2H4" stroke="#e7a05e" stroke-width=".6" opacity=".5"/>
          </pattern>
          <filter id="paper" x="0" y="0" width="100%" height="100%">
            <feTurbulence type="fractalNoise" baseFrequency=".56" numOctaves="3" stitchTiles="stitch"/>
            <feColorMatrix type="saturate" values="0"/>
          </filter>
          <path id="fir" d="M0 0l-2 11 1-1-4 9 3-1-5 10 4-2-6 10 5-1-9 13 7-2-9 11 7-2-8 9 10-2-12 12 10-2-12 12 18-3v8h4v-8l15 3-10-12 10 3-11-13 8 2-9-11 8 3-9-12 8 2-8-12 5 2-6-11 4 2-6-10 4 1-4-10 1 2Z"/>
          <g id="grove">
            <use href="#fir" transform="translate(1 6) scale(.72)"/>
            <use href="#fir" transform="translate(12 -6) scale(.78 .9)"/>
            <use href="#fir" transform="translate(24 15) scale(.5 .7)"/>
            <use href="#fir" transform="translate(34 -17) scale(.81 1.18)"/>
            <use href="#fir" transform="translate(49 -4) scale(.68 .89)"/>
            <use href="#fir" transform="translate(59 11) scale(.61 .8)"/>
          </g>
          <g id="forest"><use href="#grove"/><use href="#grove" transform="translate(71 9) scale(.83)"/><use href="#grove" transform="translate(118 3) scale(.93 1.03)"/></g>
          <path id="ridge" d="M335 122l84-6 78-51 61 27 28-12 27 10 34 6 41 26 43-10 43-23 27 5 16-8 23 12 60-13v160H335Z"/>
          <path id="field" d="M541 222Q624 169 707 159T900 150V300H425Z"/>
          <g id="window" fill="#ffd080" stroke="#382e21" stroke-width="1.4">
            <path d="M0 0h10v14H0Z"/><path d="M5 0v14M0 6h10" stroke-width=".8"/>
          </g>
        </defs>
        <path fill="url(#sky)" d="M0 0h900v300H0Z"/>
        <circle cx="681" cy="88" r="57" fill="#ffdd92"/><circle cx="681" cy="88" r="56" fill="url(#sunlines)"/>
        <path fill="#fce4b7" opacity=".55" d="M625 58q-26-2-37-7-14-7-28 2-24-1-46 7h105Zm85 18q26-2 35-8 19-10 36-2 18 4 33 10Zm-37 12q-22-2-59-5l-26 6Z"/>
        <path d="M563 62q7-1 11 4 3-6 10-7m18-12q4 0 7 4 1-5 7-7m-23 29q5-2 10 3 2-5 7-6" stroke="#183d32" fill="none" stroke-width="1.7"/>
        <use href="#ridge" fill="#729486"/><use href="#ridge" fill="url(#hatch)"/>
        <path d="M450 79q88 6 155 55 30 15 77-5l87-20 64-2 67-18v160H450Z" fill="#49766a"/>
        <path d="M438 115q127 39 239 30t223-31v116H438Z" fill="#9eb29a"/>
        <path d="M536 150h128m-166 4h115m-38 4h98m-59 5h45m-109 4h94m-32 4h48m-87 3h64m-39 3h35" stroke="#edd1a1" fill="none" opacity=".86"/>
        <g fill="#396960">
          <use href="#forest" transform="translate(653 121) scale(.43 .35)"/>
          <use href="#forest" transform="translate(726 101) scale(.62 .61)"/>
          <use href="#forest" transform="translate(817 73) scale(.82)"/>
        </g>
        <g fill="#244f46">
          <use href="#forest" transform="translate(769 111) scale(.68)"/>
          <use href="#grove" transform="translate(810 50) scale(1.38 1.56)"/>
          <use href="#grove" transform="translate(638 145) scale(.65)"/>
        </g>
        <use href="#field" fill="#c6ac65"/><use href="#field" fill="url(#hatch)"/>
        <path fill="#f9dc9e" d="M737 165q-26 11 10 16 59 10-31 52h-47q100-35 65-47-25-8-5-21Z"/>
        <g stroke="#e7c080" fill="none" stroke-width=".9" opacity=".85">
          <path d="M707 166q-79 4-159 62m160-57q-89 13-134 52m133-45q-68 9-99 47m108-41q-62 13-78 36m86-31q-48 11-57 33m114-61q15 7 111 3m-126 4q52 16 109 11m-108-6q39 20 89 20"/>
        </g>
        <g transform="translate(689 112)">
          <path d="M8 25 31 3l26 25v26L8 56Z" fill="#fae3ab"/>
          <path d="M56 28h50v26H56Z" fill="#a65232"/>
          <path d="M86 5v-18h8v28M85-13h10v3H85Z" fill="#553626"/>
          <path d="M0 30 30 0h57l27 30H54L31 5 6 30Z" fill="#513427"/>
          <path d="M32 2h53l23 25H55Z" fill="#b75531"/>
          <path d="M35 4h51l20 22H55Z" fill="url(#hatch)"/>
          <path d="M13 24h36m-38 6h41m-41 5h41m-41 5h41m-41 5h41m-41 5h41" stroke="#9e7149" opacity=".7"/>
          <path d="M27 34h10v21H27Z" fill="#3f3724"/>
          <use href="#window" transform="translate(13 34) scale(.84)"/><use href="#window" transform="translate(42 34) scale(.84)"/>
          <use href="#window" transform="translate(27 16) scale(.8)"/><use href="#window" transform="translate(65 34)"/><use href="#window" transform="translate(87 34)"/>
          <path d="M90-15q4-12-12-17-25-9-19-23-15 21 13 28 14 2 18 12" fill="#f4dbac" opacity=".65"/>
        </g>
        <g fill="#193f38">
          <use href="#grove" transform="translate(797 104) scale(.76 .89)"/>
          <use href="#grove" transform="translate(848 48) scale(1.5 1.8)"/>
          <use href="#grove" transform="translate(484 107) scale(1.54 1.05)"/>
          <use href="#grove" transform="translate(552 149) scale(.96 .73)"/>
          <path d="M362 165Q530 132 657 208T900 173v140H365Z"/>
        </g>
        <path d="M650 250q140-46 250-91v141H550Z" fill="#163d36"/>
        <path width="900" height="300" fill="#b7bcac" filter="url(#paper)" opacity=".26" d="M0 0h900v300H0Z" style="mix-blend-mode:overlay"/>
      </svg>
      <div class="identity">
        <div class="meta flex eyebrow"><span id="story-no"></span><span id="location" class="flex"><svg class="ico"><use href="#i-pin"/></svg><span id="place" class="ellipsis"></span></span></div>
        <div class="cover-actions flex">
          <button id="add" class="btn action" aria-label="Add to playlist"><svg class="ico"><use href="#i-add"/></svg><span class="play-label">Add to playlist</span></button>
        </div>
        <h2 id="title"></h2>
        <div class="flex" id="tags"></div>
      </div>
      <div class="deck">
        <div class="flex transport">
          <button id="prev" aria-label="Previous story" title="Previous story"><svg class="ico"><use href="#i-prev"/></svg></button>
          <button id="play" aria-label="Play" title="Play (Space)"><svg class="ico"><use href="#i-play"/></svg></button>
          <button id="next" aria-label="Next story" title="Next story"><svg class="ico"><use href="#i-next"/></svg></button>
          <span class="mono" id="elapsed">0:00</span>
          <div class="wave">
            <svg viewBox="0 0 704 100" preserveAspectRatio="none" aria-hidden="true">
              <defs><clipPath id="played"><rect id="progress" width="0" height="100"/></clipPath></defs>
              <path fill="#a5beb1" id="bars"/>
              <path id="past" fill="#ffcd80" clip-path="url(#played)"/>
              <rect id="needle" width="2" height="100" fill="#ffcd80"/>
            </svg>
            <input type="range" id="seek" min="0" max="1" value="0" step="1" aria-label="Story position">
          </div>
          <span class="mono" id="length"></span>
        </div>
        <div class="pair subcontrols">
          <div class="flex segment" id="mix" role="group" aria-label="Listen to">
            <button data-mode="combined" aria-pressed="true">Full mix</button>
            <button data-mode="voices_only" aria-pressed="false">Narration</button>
            <button data-mode="soundscape_only" aria-pressed="false">Ambience</button>
          </div>
          <div class="flex sound">
            <button id="mute" aria-label="Mute"><svg class="ico"><use href="#i-audio"/></svg></button>
            <input type="range" id="volume" min="0" max="1" step=".01" value="1" aria-label="Volume">
          </div>
        </div>
      </div>
      <div class="pair" hidden id="run-line"><span id="run-text"></span><button id="end-set" class="link">Stop playlist</button></div>
      <div id="message" hidden role="alert"></div>
    </div>
    <div class="detail panel">
      <section class="cues" aria-labelledby="tx-title">
        <div class="pair section-head"><h3 id="tx-title">Transcript</h3><button id="follow" aria-pressed="true" title="Follow the narration as it plays">Follow</button></div>
        <div class="scroll" id="transcript"></div>
      </section>
      <section class="cues prompts" aria-labelledby="visual-label">
        <div class="pair section-head">
          <h3 id="visual-label">Visual prompts</h3>
          <div class="flex" id="scene-nav">
            <button class="icon-btn" id="back" aria-label="Previous scene"><svg class="ico"><use href="#i-left"/></svg></button>
            <span class="mono" id="scene-counter"></span>
            <button class="icon-btn" id="forward" aria-label="Next scene"><svg class="ico"><use href="#i-right"/></svg></button>
          </div>
        </div>
        <div class="segment flex" id="path" role="group" aria-label="Visual path">
          <button data-mode="balanced" aria-pressed="true">Balanced</button>
          <button data-mode="original" aria-pressed="false" title="Original story context">Context</button>
          <button data-mode="human_figures" aria-pressed="false" title="Human figures">People</button>
        </div>
        <div id="scenes" class="flex" role="group" aria-label="Scene timeline"></div>
        <div class="prompt-body scroll" tabindex="0">
          <div class="flex" id="scene-times">
            <button id="scene-replay" title="Go to the start of this scene"><svg class="ico"><use href="#i-wave"/></svg><span id="interval"></span></button>
            <span id="held" hidden>Image held</span>
          </div>
          <p id="prompt"></p>
        </div>
      </section>
    </div>
  </section>
</main>
<dialog id="drawer" aria-labelledby="draft-label">
  <div class="drawer-head">
    <div class="pair"><h2 id="draft-label">My playlist</h2><button id="close" class="icon-btn" aria-label="Close playlist"><svg class="ico"><use href="#i-close"/></svg></button></div>
    <input type="text" id="set-name" maxlength="160" placeholder="Name this playlist" aria-label="Playlist name" autocomplete="off" spellcheck="false">
    <div class="pair"><p id="set-total"></p><button class="btn strong" id="start-set"><svg class="ico"><use href="#i-play"/></svg>Play all</button></div>
    <p id="set-status" class="muted"></p>
    <div class="pair"><span id="recipe-label"></span><button class="link" id="remix">Curate a playlist</button></div>
  </div>
  <div class="scroll" id="queue"></div>
  <div class="drawer-foot">
    <p class="muted">A one-second gap separates full stories. Save a private draft to keep the order and bookmarks. Loading a draft replaces this selection.</p>
    <div class="flex">
      <button class="btn strong" id="export"><svg class="ico"><use href="#i-save"/></svg>Save draft</button>
      <button class="btn" id="import">Load draft</button>
      <input type="file" id="load-file" accept=".json,application/json" hidden>
    </div>
    <p id="notice" role="status"></p>
  </div>
</dialog>
<dialog id="curator" aria-labelledby="curator-title">
  <div class="pair mix-head">
    <div><div class="eyebrow">Recovered Homes · .41</div><h2 id="curator-title">Curate a playlist</h2></div>
    <button class="icon-btn" id="mix-close" aria-label="Close curator"><svg class="ico"><use href="#i-close"/></svg></button>
  </div>
  <div class="mix-body">
    <section class="mix-controls scroll" aria-label="Playlist settings">
      <label for="mix-theme">Theme</label>
      <select id="mix-theme"><option value="">All themes</option></select>
      <label class="mix-check"><input id="mix-fill" type="checkbox">Allow other themes to fill spare time</label>
      <label for="minutes">Time limit in minutes</label>
      <input type="number" id="minutes" value="15" min="15" max="180" step="1" required>
      <div id="length-options" class="flex" role="group" aria-label="Preset minutes">
        <button>15</button><button>30</button><button>60</button><button>90</button><button>120</button>
      </div>
      <label for="mix-seed">Seed</label>
      <div class="flex"><input type="number" id="mix-seed" min="0" max="999999999" step="1" required>
        <button class="btn" id="another">New mix</button></div>
      <p>Keep the seed and settings to repeat a mix. Stories play in full, with one second between them.</p>
    </section>
    <section class="mix-preview" aria-label="Suggested order">
      <div class="mix-summary" role="status"><p id="mix-total"></p><p id="mix-detail"></p></div>
      <ol id="mix-list" class="scroll" tabindex="0"></ol>
    </section>
  </div>
  <div class="pair mix-foot"><p id="mix-note"></p><button class="btn strong" id="use-mix">Use this playlist</button></div>
</dialog>
<div id="toast" role="status" hidden></div>
<noscript>This private listening page needs JavaScript to play the local recordings.</noscript>
<script type="application/json" id="library-data">@@LIBRARY@@</script>
<script>
@@CLIENT@@
</script>
</body>
</html>'''
