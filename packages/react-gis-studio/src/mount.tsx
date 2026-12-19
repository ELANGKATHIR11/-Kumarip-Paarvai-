import React, {useSyncExternalStore} from 'react';
import {createRoot, type Root} from 'react-dom/client';
import type {GisDashboardProps, MountedGisApp} from '@kkh25/shared-core';
import './gis-studio.css';
import {GisDashboardApp} from './GisDashboardApp';

export type {GisDashboardProps, MountedGisApp};

/**
 * Framework-agnostic Light-DOM lifecycle bridge for mounting React GIS Studio
 * inside an Angular 19 GisDashboardHostComponent (afterNextRender + effect + DestroyRef)
 * or any SPA host container without Shadow DOM or CSS collisions.
 */
export function mountGisDashboard(
  container: HTMLElement,
  initialProps: GisDashboardProps
): MountedGisApp {
  let currentProps = initialProps;
  const listeners = new Set<() => void>();

  const subscribe = (listener: () => void) => {
    listeners.add(listener);
    return () => listeners.delete(listener);
  };
  const getSnapshot = () => currentProps;

  const BridgeHost: React.FC = () => {
    const props = useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
    return <GisDashboardApp {...props} />;
  };

  const root: Root = createRoot(container);
  root.render(<BridgeHost />);

  return {
    updateProps(next: GisDashboardProps) {
      currentProps = next;
      listeners.forEach((fn) => fn());
    },
    unmount() {
      listeners.clear();
      window.setTimeout(() => {
        root.unmount();
      }, 0);
    },
  };
}
