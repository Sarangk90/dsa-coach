import { isRemote } from "../../api/client";
import { useMemo, useState } from "react";
import { ArrowLeft, SquareCode, Shuffle } from "lucide-react";
import type { VisualTracePayload } from "../../api/types";
import { VisualTraceDrawer } from "./VisualTraceDrawer";

type Lesson = {
  trace: VisualTracePayload;
  invariant: string;
  transfer: string;
  answer: string;
  code: string;
};

function recency(variant: boolean): Lesson {
  const capacity = variant ? 3 : 2;
  const ops = ["A", "B", "A", "C", "B", "D"];
  const order: string[] = [];
  const steps = ops.map((key) => {
    const found = order.indexOf(key);
    if (found >= 0) order.splice(found, 1);
    order.unshift(key);
    const removed = order.length > capacity ? order.pop() : null;
    return {
      label: "Request " + key + " · " + (found >= 0 ? "Hit" : "Miss"),
      explanation:
        found >= 0
          ? "Move " + key + " to the front. A hit refreshes its position."
          : removed
            ? "Evict " + removed + " from the tail to make room for " + key + "."
            : "Add " + key + " at the front. There is still room.",
      nodes: order.map((value, i) => ({ id: value, value, status: i === 0 ? "active" : "idle" })),
      pointers: order.length > 1 ? { newest: 0, oldest: order.length - 1 } : { newest: 0 },
      state: { capacity, evicted: removed ?? "—" },
    };
  });
  return {
    trace: {
      kind: "linked_list",
      title: "Which entry leaves the cache?",
      subtitle: "Capacity " + capacity + " · Requests " + ops.join(" → "),
      steps,
    },
    invariant: "The front holds the most recent key. Only the tail can be evicted.",
    transfer: "Would a failed get for an absent key change the order?",
    answer:
      "No. A failed lookup adds nothing and refreshes nothing. These examples insert on a miss to model a read followed by a cache fill.",
    code: `from collections import OrderedDict

capacity = ${capacity}
cache = OrderedDict()
for key in "ABACBD":
    cache[key] = True
    cache.move_to_end(key, last=False)
    if len(cache) > capacity:
        cache.popitem()
    print(key, list(cache))
`,
  };
}

function windowSum(variant: boolean): Lesson {
  const values = variant ? [2, 1, 5, 1, 3, 2] : [4, 2, 1, 7, 3, 2];
  const width = variant ? 2 : 3;
  let best = -Infinity;
  const steps = values.slice(width - 1).map((_, left) => {
    const right = left + width - 1;
    const sum = values.slice(left, right + 1).reduce((a, b) => a + b, 0);
    best = Math.max(best, sum);
    return {
      label: left ? "Slide one position" : "Build the first window",
      values,
      window: [left, right],
      pointers: { left, right },
      explanation: left
        ? "Subtract " + values[left - 1] + " and add " + values[right] + ". Only two terms change."
        : "Add the first " + width + " elements. This is the first candidate.",
      state: { sum, best },
    };
  });
  return {
    trace: {
      kind: "array",
      title: "Find the largest fixed-width sum",
      subtitle: "Window width " + width,
      steps,
    },
    invariant: "The running total contains exactly the elements from left through right.",
    transfer: "Why initialize best from the first window instead of zero?",
    answer:
      "All windows could have negative sums. Zero would then win without being a valid window.",
    code: `nums = ${JSON.stringify(values)}
width = ${width}
total = best = sum(nums[:width])
print(total, best)
for right in range(width, len(nums)):
    left = right - width + 1
    total += nums[right] - nums[left - 1]
    best = max(best, total)
    print(total, best)
`,
  };
}

function breadthFirst(variant: boolean): Lesson {
  const graph: Record<string, string[]> = {
    A: ["B", "C"],
    B: ["D"],
    C: ["D", "E"],
    D: ["E"],
    E: [],
  };
  if (variant) graph.A.reverse();
  const edges = Object.entries(graph).flatMap(([from, targets]) =>
    targets.map((to) => ({ from, to, directed: true }))
  );
  const queue = ["A"],
    distance: Record<string, number> = { A: 0 };
  const steps: VisualTracePayload["steps"] = [];
  while (queue.length) {
    const u = queue.shift()!;
    const added = graph[u].filter((v) => !(v in distance));
    for (const v of added) {
      distance[v] = distance[u] + 1;
      queue.push(v);
    }
    steps.push({
      label: "Visit " + u + " · Distance " + distance[u],
      explanation: added.length
        ? "Mark " + added.join(" and ") + " seen and enqueue at distance " + (distance[u] + 1) + "."
        : "All outgoing neighbors are already seen or there are no outgoing edges.",
      nodes: Object.keys(graph).map((id) => ({
        id,
        label: id,
        status:
          id === u ? "active" : queue.includes(id) ? "queued" : id in distance ? "visited" : "idle",
      })),
      edges,
      frontier: [...queue],
      frontier_label: "Queue",
      state: { ...distance },
    });
  }
  return {
    trace: {
      kind: "graph",
      title: "Explore one layer at a time",
      subtitle: "Start at A · Edges have equal cost",
      steps,
    },
    invariant:
      "Each vertex enters the queue once. Its first recorded distance is the fewest edges from A.",
    transfer: "If you visit C before B, does the distance to D change?",
    answer:
      "No. Both routes have two edges. The chosen parent may change. Try the other neighbor order.",
    code: `from collections import deque

graph = ${JSON.stringify(graph)}
queue = deque(["A"])
distance = {"A": 0}
while queue:
    u = queue.popleft()
    for v in graph[u]:
        if v not in distance:
            distance[v] = distance[u] + 1
            queue.append(v)
    print(u, list(queue), distance)
`,
  };
}

function gridPaths(variant: boolean): Lesson {
  const size = variant ? 4 : 3;
  const rows: (number | string)[][] = Array.from({ length: 3 }, () => Array(size).fill("·"));
  const steps: VisualTracePayload["steps"] = [];
  for (let r = 0; r < 3; r++)
    for (let c = 0; c < size; c++) {
      const deps = [
        [r - 1, c],
        [r, c - 1],
      ].filter(([i, j]) => i >= 0 && j >= 0);
      const count = deps.length ? deps.reduce((sum, [i, j]) => sum + Number(rows[i][j]), 0) : 1;
      rows[r][c] = count;
      steps.push({
        rows: rows.map((row) => [...row]),
        active_cells: [[r, c]],
        dependency_cells: deps,
        label: "Reach (" + r + ", " + c + ")",
        explanation: deps.length
          ? "The highlighted predecessors contribute " +
            deps.map(([i, j]) => rows[i][j]).join(" + ") +
            " = " +
            count +
            "."
          : "Start with one way to occupy the first cell.",
      });
    }
  return {
    trace: {
      kind: "grid",
      title: "Count paths through a grid",
      subtitle: "Move only right or down from the upper left.",
      steps,
    },
    invariant:
      "Each filled cell counts every path ending there exactly once, grouped by its last move.",
    transfer: "What changes if a cell is blocked?",
    answer:
      "Set its count to zero. Later cells can still be reached through their other predecessor.",
    code: `cols = ${size}
dp = [[0] * cols for _ in range(3)]
dp[0][0] = 1
for r in range(3):
    for c in range(cols):
        if r:
            dp[r][c] += dp[r-1][c]
        if c:
            dp[r][c] += dp[r][c-1]
    print(dp[r])
`,
  };
}

const lessons = {
  "Sliding window": windowSum,
  "LRU cache": recency,
  "Breadth-first search": breadthFirst,
  "Grid paths": gridPaths,
};

export function VisualLab({
  onStep,
  onClose,
  onEdit,
  keyboardNavigation,
}: {
  onStep: (context: string) => void;
  onClose: () => void;
  onEdit: (code: string) => void;
  keyboardNavigation: boolean;
}) {
  const [topic, setTopic] = useState<keyof typeof lessons>("Sliding window");
  const [variant, setVariant] = useState(false);
  const lesson = useMemo(() => lessons[topic](variant), [topic, variant]);
  return (
    <section className="studio-lab" aria-label="Visual lab">
      <header>
        <button onClick={onClose}>
          <ArrowLeft size={15} />
          Coach
        </button>
        <span className="studio-kicker">Visual lab · Local</span>
      </header>
      <div className="studio-topics">
        {(Object.keys(lessons) as Array<keyof typeof lessons>).map((t) => (
          <button
            key={t}
            aria-pressed={t === topic}
            onClick={() => {
              setTopic(t);
              setVariant(false);
            }}
          >
            {t}
          </button>
        ))}
      </div>
      <VisualTraceDrawer
        onStep={onStep}
        key={topic + variant}
        keyboardNavigation={keyboardNavigation}
        trace={lesson.trace}
      />
      <div className="studio-rule">
        <strong>What stays true?</strong>
        <p>{lesson.invariant}</p>
      </div>
      <details key={topic}>
        <summary>{lesson.transfer}</summary>
        <p>{lesson.answer}</p>
      </details>
      <footer>
        <button onClick={() => setVariant((v) => !v)}>
          <Shuffle size={15} />
          Change example
        </button>
        {!isRemote() && (
          <button onClick={() => onEdit(lesson.code)}>
            <SquareCode size={15} />
            Open in editor
          </button>
        )}
      </footer>
    </section>
  );
}
