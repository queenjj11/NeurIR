import { useEffect, useRef } from 'react';
import cytoscape, { type Core } from 'cytoscape';
import type { Element } from './graphModel';

type Props = {
  elements: Element[];
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  onExpand: (id: string) => void;
  fitSignal: number;
};

/** Fit everything, but never zoom a tiny graph in past readable size. */
function fitClamped(cy: Core, animate: boolean) {
  const eles = cy.elements();
  if (eles.empty()) return;
  if (!animate) {
    cy.fit(eles, 40);
    if (cy.zoom() > 1.3) { cy.zoom(1.3); cy.center(eles); }
    return;
  }
  const probe = cy.zoom(), pan = { ...cy.pan() };
  cy.fit(eles, 40);
  const zoom = Math.min(cy.zoom(), 1.3);
  cy.zoom(probe); cy.pan(pan);
  cy.animate({ zoom, center: { eles } } as any, { duration: 300 });
}

const STYLE: cytoscape.StylesheetJson = [
  { selector: 'node', style: {
    'background-color': 'data(color)', shape: 'data(shape)' as any, width: 'data(size)', height: 'data(size)',
    label: 'data(label)', 'font-family': 'Source Sans 3, sans-serif', 'font-size': 10, color: '#292a25',
    'text-valign': 'bottom', 'text-margin-y': 5, 'text-wrap': 'wrap', 'text-max-width': '130px',
    'text-background-color': '#f6f2e9', 'text-background-opacity': 0.85, 'text-background-padding': '2px',
    'min-zoomed-font-size': 7, 'border-width': 1.5, 'border-color': '#f6f2e9',
  } },
  { selector: 'node.reference-only', style: {
    'background-color': '#f6f2e9', 'border-color': 'data(color)', 'border-width': 2.5, 'border-style': 'dashed',
  } },
  { selector: 'node:selected', style: { 'border-color': '#292a25', 'border-width': 3.5, 'border-style': 'solid' } },
  { selector: 'node.faded', style: { opacity: 0.25 } },
  { selector: 'edge', style: {
    width: 1.2, 'line-color': '#a8a294', 'curve-style': 'bezier', 'target-arrow-shape': 'triangle',
    'target-arrow-color': '#a8a294', 'arrow-scale': 0.8, label: 'data(label)', 'font-size': 8,
    'font-family': 'DM Mono, monospace', color: '#77776c', 'text-rotation': 'autorotate',
    'text-background-color': '#f6f2e9', 'text-background-opacity': 0.9, 'min-zoomed-font-size': 9,
  } },
  { selector: 'edge.cites', style: { 'line-color': '#a44932', 'target-arrow-color': '#a44932', width: 1.8 } },
  { selector: 'edge.symmetric', style: { 'target-arrow-shape': 'none' } },
  { selector: 'edge.unverified', style: { 'line-style': 'dashed', 'line-dash-pattern': [4, 3] } },
  { selector: 'edge.faded', style: { opacity: 0.12 } },
  { selector: 'edge.highlight', style: { width: 2.6, 'line-color': '#292a25', 'target-arrow-color': '#292a25', color: '#292a25' } },
];

export default function GraphCanvas({ elements, selectedId, onSelect, onExpand, fitSignal }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const cy = useRef<Core | null>(null);
  const layoutRunning = useRef(false);
  const activeLayout = useRef<cytoscape.Layouts | null>(null);
  const fitPending = useRef(false);
  const handlers = useRef({ onSelect, onExpand });
  handlers.current = { onSelect, onExpand };

  useEffect(() => {
    const instance = cytoscape({
      container: container.current, style: STYLE, minZoom: 0.15, maxZoom: 3.5,
      boxSelectionEnabled: false,
    });
    instance.on('tap', 'node', e => handlers.current.onSelect(e.target.id()));
    instance.on('dbltap', 'node', e => handlers.current.onExpand(e.target.id()));
    instance.on('tap', e => { if (e.target === instance) handlers.current.onSelect(null); });
    cy.current = instance;
    return () => {
      activeLayout.current?.stop();  // an animated layout must not outlive the instance
      instance.elements().stop(true, false);
      instance.stop();
      instance.destroy();
      cy.current = null;
    };
  }, []);

  useEffect(() => {
    const instance = cy.current;
    if (!instance) return;
    const wanted = new Set(elements.map(e => String(e.data.id)));
    const known = new Set(instance.elements().map(e => e.id()));
    instance.batch(() => {
      instance.elements().filter(e => !wanted.has(e.id())).remove();
      for (const el of elements) {
        const existing = instance.getElementById(String(el.data.id));
        if (existing.nonempty()) {
          existing.data(el.data);
          existing.classes(el.classes || '');
        }
      }
      const added = elements.filter(e => !known.has(String(e.data.id)));
      // New nodes start next to an existing neighbour so expansion grows outward.
      for (const el of added.filter(e => e.group === 'nodes')) {
        const neighbour = elements.find(e => e.group === 'edges' && known.has(String(
          e.data.source === el.data.id ? e.data.target : e.data.target === el.data.id ? e.data.source : '')));
        const anchorId = neighbour ? String(neighbour.data.source === el.data.id ? neighbour.data.target : neighbour.data.source) : null;
        const anchor = anchorId ? instance.getElementById(anchorId).position() : { x: 0, y: 0 };
        instance.add({ ...el, position: { x: anchor.x + (Math.random() - 0.5) * 80, y: anchor.y + (Math.random() - 0.5) * 80 } });
      }
      instance.add(added.filter(e => e.group === 'edges'));
    });
    const addedCount = elements.filter(e => !known.has(String(e.data.id))).length;
    if (addedCount > 0) {
      const big = instance.nodes().length > 250;
      // Nothing kept from the previous canvas: lay out from scratch and fit.
      const fresh = !elements.some(e => known.has(String(e.data.id)));
      const layout = instance.layout({
        // 'end' computes positions synchronously and only animates the result with
        // element animations, which stop cleanly if the component unmounts.
        name: 'cose', animate: big ? false : 'end', animationDuration: 450, randomize: fresh,
        nodeRepulsion: () => 9000, idealEdgeLength: () => 85, numIter: big ? 600 : 1200, fit: false, padding: 40,
      } as cytoscape.LayoutOptions);
      activeLayout.current?.stop();
      activeLayout.current = layout;
      layoutRunning.current = true;
      if (fresh) fitPending.current = true;
      layout.one('layoutstop', () => {
        layoutRunning.current = false;
        if (activeLayout.current === layout) activeLayout.current = null;
        if (cy.current !== instance) return;
        if (fitPending.current) { fitPending.current = false; fitClamped(instance, false); }
      });
      layout.run();
    }
  }, [elements]);

  useEffect(() => {
    const instance = cy.current;
    if (!instance) return;
    instance.elements().removeClass('faded highlight').unselect();
    if (selectedId) {
      const node = instance.getElementById(selectedId);
      if (node.nonempty()) {
        node.select();
        const hood = node.closedNeighborhood();
        instance.elements().not(hood).addClass('faded');
        node.connectedEdges().addClass('highlight');
      }
    }
  }, [selectedId, elements]);

  useEffect(() => {
    if (!fitSignal || !cy.current) return;
    if (layoutRunning.current) fitPending.current = true;  // fit once the layout settles
    else fitClamped(cy.current, true);
  }, [fitSignal]);

  return <div className="kg-canvas" ref={container} role="img" aria-label="Knowledge graph visualisation" />;
}
