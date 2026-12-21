// One still panorama, two views. The changelog looks up into the upper sky.
(() => {
  const canvas=document.querySelector('#download canvas');
  const c=canvas.getContext('2d',{alpha:false});
  if(!c)return;
  function draw(){
    const w=canvas.clientWidth,h=canvas.clientHeight/2;
    if(!w||!h)return;
    const d=Math.min(devicePixelRatio,2,2560/w,2048/h);
    canvas.width=Math.round(w*d);
    canvas.height=Math.round(h*2*d);
    c.setTransform(d,0,0,d,0,0);
    let seed=1962;
    const rand=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/4294967296);
    const horizon=h*(w<=740?1.73:1.665);
    const gradient=c.createLinearGradient(0,0,0,h*2);
    for(const [stop,color] of [[0,'#030611'],[.28,'#081325'],[.52,'#040912'],
      [.73,'#0b2135'],[horizon/(2*h),'#32647b'],[horizon/(2*h)+.003,'#092335'],[1,'#020810']]){
      gradient.addColorStop(stop,color);
    }
    c.fillStyle=gradient;
    c.fillRect(0,0,w,2*h);
    function haze(x,y,rx,ry,color){
      c.save();c.translate(x,y);c.scale(rx,ry);
      const glow=c.createRadialGradient(0,0,0,0,0,1);
      glow.addColorStop(0,color);
      glow.addColorStop(1,color.slice(0,7)+'00');
      c.fillStyle=glow;c.fillRect(-1,-1,2,2);c.restore();
    }
    haze(w*.93,h*.23,w*.58,h*.63,'#3657ab46');
    haze(w*.08,h*.82,w*.52,h*.49,'#13497262');
    haze(w*.5,horizon,w*.38,h*.25,'#2874be55');
    haze(w*.5,horizon,w*.10,h*.20,'#81d5ff49');
    // A diagonal band of starlight continues past the top of the download view.
    c.save();c.beginPath();c.rect(0,0,w,horizon);c.clip();
    const arc=u=>.84-.76*u+.10*Math.sin(5*u);
    for(let i=0;i<420;i++){
      const u=rand(),v=arc(u)+.35*(rand()+rand()-1);
      haze(u*w,v*h,w*(.02+.14*rand()),h*(.02+.09*rand()),i%3?'#326da315':'#716ac518');
    }
    for(let i=0;i<Math.min(12000,w*h/155);i++){
      const u=rand(),v=i%2?rand()*horizon/h:arc(u)+.34*(rand()+rand()-1);
      const x=u*w,y=h*v,s=.22+rand()**12*1.36;
      c.globalAlpha=(.25+.68*rand())*Math.min(1,Math.max(0,(horizon-y)/(.28*h)));
      c.fillStyle=i%5?'#d4edff':'#88bcff';
      c.beginPath();c.arc(x,y,s,0,2*Math.PI);c.fill();
      if(s>1.36&&rand()>.44){
        haze(x,y,9,9,'#78c1ff7a');haze(x,y,1,8,'#c8efffcd');haze(x,y,6,1,'#d5f5ffff');
      }
    }
    c.restore();
    for(let k=0;k<3;k++){
      c.fillStyle=['#0b203661','#06182791','#03121ed1'][k];
      c.beginPath();c.moveTo(0,horizon+1);
      for(let x=0;x<=w+3;x+=3){
        const v=x/w;
        const taper=Math.max(0,1-v*(2.2+k))+Math.max(0,1-(1-v)*(6+2*k));
        const ridge=.052+.018*Math.sin(24*v+2*k)+.012*Math.cos(58*v-4*k)+.006*Math.sin(117*v+3*k)+rand()*.004;
        c.lineTo(x,horizon-h*taper*ridge*(1-.24*k));
      }
      c.lineTo(w,horizon+1);c.closePath();c.fill();
    }
  }
  new ResizeObserver(draw).observe(canvas);
})();
