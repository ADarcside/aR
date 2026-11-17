/**
 * Namma Space: balcony views. The venue config picks one with corridor.balcony.view; only "jungle"
 * is built so far. To add one (future: "beach", "mountains", "prp" = VIT's PRP building from photos),
 * write a function like jungleView, register it here and in pipeline/venue.py BALCONY_VIEWS.
 */

import type * as THREE from 'three';
import { jungleView } from './jungle.js';

export interface BalconyViewParams {
  /** Middle of the railing on the floor plan */
  edge: [number, number];
  /** Unit direction looking out from the balcony */
  facing: [number, number];
  /** Height of the ground outside (negative: the corridor is on an upper floor) */
  groundY: number;
}

/** Builds the view as a group; group.userData.update(seconds) moves the animals, people and birds */
export type BalconyView = (p: BalconyViewParams) => THREE.Group;

export const BALCONY_VIEWS: Record<string, BalconyView> = {
  jungle: jungleView,
};
