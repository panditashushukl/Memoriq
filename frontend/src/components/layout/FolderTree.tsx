import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useAutoAnimate } from "@formkit/auto-animate/react";
import { ChevronRight, Folder, FolderOpen } from "lucide-react";
import type { FolderTreeNode } from "../../types/api";

interface FolderTreeProps {
  nodes: FolderTreeNode[];
  onNavigate?: () => void;
  compact?: boolean;
}

export function FolderTree({ nodes, onNavigate, compact = false }: FolderTreeProps) {
  const [parentRef] = useAutoAnimate<HTMLUListElement>();

  if (nodes.length === 0) {
    return (
      <p className="px-3 py-2 text-xs text-[var(--text-muted)]">
        No folders yet. Create your first folder to organize cards.
      </p>
    );
  }

  return (
    <ul ref={parentRef} className="space-y-0.5" role="tree" aria-label="Study folders">
      {nodes.map((node) => (
        <FolderTreeItem key={node.id} node={node} onNavigate={onNavigate} compact={compact} />
      ))}
    </ul>
  );
}

function FolderTreeItem({
  node,
  onNavigate,
  compact,
}: {
  node: FolderTreeNode;
  onNavigate?: () => void;
  compact: boolean;
}) {
  const { folderId } = useParams<{ folderId: string }>();
  const isActive = folderId === node.id;
  const [expanded, setExpanded] = useState(node.depth < 1);
  const [childrenRef] = useAutoAnimate<HTMLUListElement>();
  const hasChildren = node.children.length > 0;

  return (
    <li role="treeitem" aria-expanded={hasChildren ? expanded : undefined}>
      <div
        className={`group flex min-h-[44px] items-center gap-1 rounded-xl px-1.5 transition lg:min-h-[38px] ${
          isActive
            ? "bg-[var(--brand-soft)] text-[var(--brand-text)]"
            : "text-[var(--text-secondary)] hover:bg-[var(--bg-muted)] hover:text-[var(--text-primary)]"
        }`}
      >
        <button
          type="button"
          onClick={() => hasChildren && setExpanded((e) => !e)}
          aria-label={expanded ? `Collapse ${node.name}` : `Expand ${node.name}`}
          aria-hidden={!hasChildren}
          tabIndex={hasChildren ? 0 : -1}
          className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg lg:h-7 lg:w-7 ${
            hasChildren
              ? "text-[var(--text-muted)] hover:bg-black/5 dark:hover:bg-white/10"
              : "pointer-events-none opacity-0"
          }`}
        >
          <ChevronRight
            className={`h-4 w-4 transition-transform duration-150 ${expanded ? "rotate-90" : ""}`}
            aria-hidden="true"
          />
        </button>

        <Link
          to={`/folders/${node.id}`}
          onClick={onNavigate}
          className="flex min-w-0 flex-1 items-center gap-2 py-1.5 pr-1 text-sm font-medium"
        >
          {isActive || (hasChildren && expanded) ? (
            <FolderOpen
              className="h-4 w-4 shrink-0"
              style={{ color: node.color || "var(--brand)" }}
              aria-hidden="true"
            />
          ) : (
            <Folder
              className="h-4 w-4 shrink-0"
              style={{ color: node.color || "var(--text-muted)" }}
              aria-hidden="true"
            />
          )}
          <span className="truncate">{node.name}</span>
        </Link>

        {!compact && (
          <div className="flex shrink-0 items-center gap-1 pr-1 text-[11px] font-semibold tabular-nums">
            {node.stats.subtree_due > 0 && (
              <span
                title={`${node.stats.direct_due} direct / ${node.stats.subtree_due} total due`}
                className="rounded-md bg-indigo-500/12 px-1.5 py-0.5 text-indigo-700 dark:bg-indigo-400/20 dark:text-indigo-200"
              >
                {node.stats.subtree_due}
              </span>
            )}
            <span
              title={`${node.stats.direct_practiced} direct / ${node.stats.subtree_practiced} total practiced`}
              className="rounded-md bg-[var(--bg-muted)] px-1.5 py-0.5 text-[var(--text-muted)]"
            >
              {node.stats.subtree_practiced}
            </span>
          </div>
        )}
      </div>

      {hasChildren && expanded && (
        <ul ref={childrenRef} className="ml-4 mt-0.5 space-y-0.5 border-l border-[var(--border-subtle)] pl-1.5" role="group">
          {node.children.map((child) => (
            <FolderTreeItem
              key={child.id}
              node={child}
              onNavigate={onNavigate}
              compact={compact}
            />
          ))}
        </ul>
      )}
    </li>
  );
}
