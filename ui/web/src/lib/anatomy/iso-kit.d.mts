export interface Projection {
  origin: [number, number];
  scale: number;
  azimuth: number;
  elevation: number;
}
export function fitProjection(
  points: [number, number, number][],
  width: number,
  height: number,
  options?: { pad?: number; azimuth?: number; elevation?: number },
): Projection;
export function iso(pt: [number, number, number], P: Projection): [number, number];
export function depthOf(pt: [number, number, number], P: Projection): number;
export function ring(cx: number, cy: number, r: number, z: number, P: Projection, steps?: number): string;
export function cylinder(
  cx: number,
  cy: number,
  r: number,
  z: number,
  height: number,
  P: Projection,
  steps?: number,
  phase?: number,
): any;
export function roundedPlan(
  spec: { x: number; y: number; w: number; d: number; r: number },
  steps?: number,
): [number, number][];
export function extrude(
  ring: [number, number][],
  z: number,
  height: number,
  P: Projection,
  options?: { convex?: boolean },
): any;
export function solidSvg(paths: any, style?: Record<string, any>): string;
export function lineSvg(d: string, style?: Record<string, any>): string;
export function fadedSvg(ribs: any, style?: Record<string, any>): string;
export function figureSvg(spec: { width: number; height: number; label: string; body: string[] }): string;
export function translateAlong(P: Projection, pt: [number, number, number]): string;
