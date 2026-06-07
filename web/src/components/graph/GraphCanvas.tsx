"use client";

import type { Core } from "cytoscape";
import { useEffect, useRef } from "react";

import type { GraphNode, GraphSlice } from "@/lib/types";

// Interactive call/dependency graph via Cytoscape (loaded client-side). Node color encodes
// test coverage; node size encodes centrality; low-confidence edges render dashed
// (docs/05 §5.6, doc 02 §2.4). Clicking a node calls onNodeClick.
export function GraphCanvas({
  slice,
  onNodeClick,
}: {
  slice: GraphSlice;
  onNodeClick: (node: GraphNode) => void;
}) {
  const ref = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let cy: Core | null = null;
    let cancelled = false;

    (async () => {
      const cytoscape = (await import("cytoscape")).default;
      if (cancelled || !ref.current) return;

      const byId = new Map(slice.nodes.map((n) => [n.id, n]));
      const elements = [
        ...slice.nodes.map((n) => ({
          data: {
            id: n.id,
            label: n.name.length > 24 ? n.name.slice(0, 22) + "…" : n.name,
            size: 16 + Math.round((n.centrality ?? 0) * 34),
            color: n.type === "module" ? "#6366f1" : n.has_test ? "#22c55e" : "#a3a3a3",
          },
        })),
        ...slice.edges
          .filter((e) => byId.has(e.source) && byId.has(e.target))
          .map((e, i) => ({
            data: { id: `e${i}`, source: e.source, target: e.target },
            classes: (e.confidence ?? 1) < 0.7 ? "uncertain" : "",
          })),
      ];

      const style = [
        {
          selector: "node",
          style: {
            "background-color": "data(color)",
            width: "data(size)",
            height: "data(size)",
            label: "data(label)",
            "font-size": 8,
            color: "#e5e5e5",
            "text-valign": "bottom",
            "text-margin-y": 2,
            "min-zoomed-font-size": 6,
          },
        },
        {
          selector: "edge",
          style: {
            width: 1,
            "line-color": "#404040",
            "target-arrow-color": "#404040",
            "target-arrow-shape": "triangle",
            "arrow-scale": 0.6,
            "curve-style": "bezier",
          },
        },
        { selector: "edge.uncertain", style: { "line-style": "dashed", "line-color": "#525252" } },
        { selector: "node:selected", style: { "border-width": 2, "border-color": "#fff" } },
      ];
      const layout =
        slice.level === "module"
          ? { name: "cose", animate: false, idealEdgeLength: () => 80, nodeRepulsion: () => 8000 }
          : { name: "concentric", animate: false, levelWidth: () => 4 };

      cy = cytoscape({
        container: ref.current,
        elements,
        /* eslint-disable @typescript-eslint/no-explicit-any */
        style: style as any,
        layout: layout as any,
        /* eslint-enable @typescript-eslint/no-explicit-any */
        wheelSensitivity: 0.2,
      });

      cy.on("tap", "node", (evt) => {
        const node = byId.get(evt.target.id());
        if (node) onNodeClick(node);
      });
    })();

    return () => {
      cancelled = true;
      cy?.destroy();
    };
  }, [slice, onNodeClick]);

  return <div ref={ref} className="h-full w-full rounded-md border border-neutral-800 bg-neutral-950" />;
}
