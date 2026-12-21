export function frameOf(
  origin: [number, number, number],
  axis: [number, number, number],
  u: [number, number, number],
  v: [number, number, number],
): any;
export function solidOf(profile: number[][], frame: any, P: any, options?: { steps?: number }): any;
export function ribsOf(
  frame: any,
  s0: number,
  s1: number,
  r0: number,
  count: number,
  P: any,
  options?: { r1?: number; fade?: [number, number] },
): any;
export function sphereOf(center: [number, number, number], r: number, P: any, options?: { steps?: number }): any;
