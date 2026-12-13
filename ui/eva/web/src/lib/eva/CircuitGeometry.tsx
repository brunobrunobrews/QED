// Each trace terminates at the edge of the package, leaving open contacts visible.
export function tracePath(x:number,y:number,endX:number,endY:number) {
  const dx=endX-x, dy=endY-y;
  const turn=Math.max(0,Math.min(Math.abs(dy),Math.abs(dx)-16));
  const run=(dx-Math.sign(dx)*turn)/2;
  const side=Math.sign(dx)*turn/2, rise=Math.sign(dy)*turn/2;
  return `M${x} ${y} h${run} l${side} ${rise} V${endY-rise} l${side} ${rise} H${endX}`;
}

export function Package({open}:{open:boolean}) {
  // Opposing socket and tongue. No hidden conductor crosses the gap.
  return open ? <>
    <path d="M-71 -18H-10V-6H-23V6H-10V18H-71Z"/>
    <path d="M17 -18H71V18H17V6H4V-6H17Z"/>
  </> : <path d="M-71 -18H71V18H-71Z"/>;
}
