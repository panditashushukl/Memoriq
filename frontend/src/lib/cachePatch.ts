import type { QueryClient } from "@tanstack/react-query";
import type {
  DashboardOut,
  FolderCountDelta,
  FolderListResponse,
  FolderTreeNode,
} from "../types/api";

function applyDeltasToTree(
  nodes: FolderTreeNode[],
  deltaMap: Map<string, FolderCountDelta>,
): FolderTreeNode[] {
  return nodes.map((node) => {
    const d = deltaMap.get(node.id);
    const updatedChildren = applyDeltasToTree(node.children, deltaMap);
    if (!d && updatedChildren === node.children) return node;
    const stats = { ...node.stats };
    if (d) {
      stats.subtree_total = Math.max(0, stats.subtree_total + d.total_delta);
      stats.subtree_due = Math.max(0, stats.subtree_due + d.due_delta);
      stats.subtree_practiced = Math.max(0, stats.subtree_practiced + d.practiced_delta);
      if (node.id === d.folder_id && d.total_delta !== 0) {
        // Direct delta only applied to leaf target passed first when calling patcher
      }
    }
    return { ...node, stats, children: updatedChildren };
  });
}

/**
 * Targeted cache patcher avoiding cascading refetch storms after reviews or card mutations.
 * Patches both direct/subtree counts in `["folders"]` and top-level counters in `["dashboard"]`.
 */
export function patchFolderAndDashboardDeltas(
  queryClient: QueryClient,
  deltas: FolderCountDelta[],
  options?: {
    directFolderId?: string;
    reviewedDelta?: number;
  },
): void {
  if (deltas.length === 0 && !options?.reviewedDelta) return;

  const deltaMap = new Map<string, FolderCountDelta>();
  for (const d of deltas) {
    const existing = deltaMap.get(d.folder_id);
    if (existing) {
      existing.total_delta += d.total_delta;
      existing.due_delta += d.due_delta;
      existing.practiced_delta += d.practiced_delta;
    } else {
      deltaMap.set(d.folder_id, { ...d });
    }
  }

  const directId = options?.directFolderId ?? deltas[0]?.folder_id;

  queryClient.setQueryData<FolderListResponse>(["folders"], (old) => {
    if (!old) return old;
    const updatedFolders = old.folders.map((f) => {
      const d = deltaMap.get(f.id);
      if (!d) return f;
      const isDirect = f.id === directId;
      return {
        ...f,
        stats: {
          direct_total: isDirect
            ? Math.max(0, f.stats.direct_total + d.total_delta)
            : f.stats.direct_total,
          direct_due: isDirect
            ? Math.max(0, f.stats.direct_due + d.due_delta)
            : f.stats.direct_due,
          direct_practiced: isDirect
            ? Math.max(0, f.stats.direct_practiced + d.practiced_delta)
            : f.stats.direct_practiced,
          subtree_total: Math.max(0, f.stats.subtree_total + d.total_delta),
          subtree_due: Math.max(0, f.stats.subtree_due + d.due_delta),
          subtree_practiced: Math.max(0, f.stats.subtree_practiced + d.practiced_delta),
        },
      };
    });

    const folderStatsById = new Map(updatedFolders.map((f) => [f.id, f.stats]));
    const syncTree = (nodes: FolderTreeNode[]): FolderTreeNode[] =>
      nodes.map((node) => ({
        ...node,
        stats: folderStatsById.get(node.id) ?? node.stats,
        children: syncTree(node.children),
      }));

    return {
      folders: updatedFolders,
      tree: updatedFolders.length > 0 ? syncTree(old.tree) : applyDeltasToTree(old.tree, deltaMap),
    };
  });

  // Top-level dashboard aggregates use the leaf delta (index 0) once so ancestor roll-ups aren't double-counted
  const primaryDelta = directId ? deltaMap.get(directId) : deltas[0];
  queryClient.setQueryData<DashboardOut>(["dashboard"], (old) => {
    if (!old) return old;
    return {
      ...old,
      total_questions: Math.max(0, old.total_questions + (primaryDelta?.total_delta ?? 0)),
      due_now: Math.max(0, old.due_now + (primaryDelta?.due_delta ?? 0)),
      practiced_count: Math.max(0, old.practiced_count + (primaryDelta?.practiced_delta ?? 0)),
      reviewed_today: Math.max(0, old.reviewed_today + (options?.reviewedDelta ?? 0)),
      root_folders: old.root_folders.map((rf) => {
        const d = deltaMap.get(rf.id);
        if (!d) return rf;
        const isDirect = rf.id === directId;
        return {
          ...rf,
          stats: {
            direct_total: isDirect
              ? Math.max(0, rf.stats.direct_total + d.total_delta)
              : rf.stats.direct_total,
            direct_due: isDirect
              ? Math.max(0, rf.stats.direct_due + d.due_delta)
              : rf.stats.direct_due,
            direct_practiced: isDirect
              ? Math.max(0, rf.stats.direct_practiced + d.practiced_delta)
              : rf.stats.direct_practiced,
            subtree_total: Math.max(0, rf.stats.subtree_total + d.total_delta),
            subtree_due: Math.max(0, rf.stats.subtree_due + d.due_delta),
            subtree_practiced: Math.max(0, rf.stats.subtree_practiced + d.practiced_delta),
          },
        };
      }),
    };
  });
}
