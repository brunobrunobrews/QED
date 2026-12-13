import { useEffect, useRef } from 'react';

export function EvaWaveformStrip({
  active = false,
  intensity = 0.45,
  pulseKey = 0,
  height = 140,
  className,
}: {
  active?: boolean;
  intensity?: number;
  pulseKey?: number;
  height?: number;
  className?: string;
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const pulseRef = useRef(0);

  useEffect(() => {
    if (pulseKey > 0) pulseRef.current = 1;
  }, [pulseKey]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    let raf = 0;
    const start = performance.now();
    const motion = matchMedia('(prefers-reduced-motion: reduce)');
    const render = () => {
      cancelAnimationFrame(raf);
      const still = motion.matches || document.documentElement.dataset.motion === 'off';
      const t = still ? 0 : (performance.now() - start) / 1000;
      const w = canvas.clientWidth || 240, h = canvas.clientHeight || height;
      const d = window.devicePixelRatio || 1;
      if (canvas.width !== Math.round(w*d) || canvas.height !== Math.round(h*d)) {
        canvas.width = Math.round(w*d);
        canvas.height = Math.round(h*d);
      }
      ctx.setTransform(d, 0, 0, d, 0, 0);
      ctx.fillStyle = '#030104';
      ctx.fillRect(0, 0, w, h);
      const phase = t * (active ? 0.75 + intensity : 0.32);
      const spread = 2.65 + 0.32*Math.sin(t*0.7) + intensity*0.4 + pulseRef.current*0.3;
      ctx.globalCompositeOperation = 'lighter';
      // Offset carriers interleave into a luminous wire mesh.
      for (let i = 0; i < 26; i++) {
        const offset = (i/25 - 0.5)*spread;
        const y = (x: number) => h*(0.505 - 0.277*Math.sin(6.05*x/w + phase + offset));
        ctx.beginPath();
        for (let x = 0; x <= w+2; x += 2) ctx.lineTo(x, y(x));
        ctx.strokeStyle = ['#ff222caa','#5365ffdf','#ff533786','#ad48ffc9'][i%4];
        ctx.lineWidth = 0.95;
        ctx.stroke();
        ctx.globalAlpha = 0.17;
        ctx.lineWidth = 3;
        ctx.stroke();
        ctx.globalAlpha = 1;
      }
      ctx.globalCompositeOperation = 'source-over';
      ctx.strokeStyle = ctx.fillStyle = '#ffdfd4';
      ctx.shadowColor = '#ff674e';
      ctx.shadowBlur = 3;
      ctx.lineWidth = 1;
      ctx.beginPath();
      const line = (x:number,y:number,dx:number,dy:number) => {
        ctx.moveTo(x,y);
        ctx.lineTo(x+dx,y+dy);
      };
      for (const y of [0.115,0.88]) line(0,h*y,w,0);
      for (let i=1;i<48;i++) line(w*.09,h*(.115+i*.765/48),i%4 ? 3 : 6,0);
      for (let i=0;i<4;i++) for (const j of [.17,.48,.79]) {
        const x=w*(.16+i*.23);
        line(x-3,h*j,6,0);
        line(x,h*j-3,0,6);
      }
      ctx.font = 'bold 10px monospace';
      ctx.textAlign = 'center';
      for (let i=-50;i<=50;i++) {
        const x=w*(.5+i/110);
        line(x,h*.89,0,i%5 ? 1 : i%10 ? 3 : 5);
        if (!(i%10)) ctx.fillText((i>0?'+':'')+i/10,x,h-2);
      }
      ctx.stroke();
      ctx.textAlign='right';
      ctx.fillText('? '+Math.floor(t/60)+':'+(t%60).toFixed(3).padStart(6,'0'),w-4,h*.09);
      ctx.shadowBlur=0;
      pulseRef.current = Math.max(0,pulseRef.current-.025);
      if (!still) raf=requestAnimationFrame(render);
    };
    const observer = new ResizeObserver(render);
    observer.observe(canvas);
    const settings = new MutationObserver(render);
    settings.observe(document.documentElement,{attributes:true,attributeFilter:['data-motion']});
    motion.addEventListener('change',render);
    render();
    return () => {
      observer.disconnect();
      settings.disconnect();
      motion.removeEventListener('change',render);
      cancelAnimationFrame(raf);
    };
  }, [active, intensity, height]);

  return (
    <canvas
      ref={canvasRef}
      className={['eva-wave-canvas', className].filter(Boolean).join(' ')}
      style={{ width: '100%', height: `${height}px`, aspectRatio: '16/9', display: 'block' }}
    />
  );
}
