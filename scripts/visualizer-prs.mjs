import { readFile } from "node:fs/promises";

const query = `query($owner: String!, $repo: String!) {
  repository(owner: $owner, name: $repo) {
    pullRequests(first: 30, orderBy: { field: CREATED_AT, direction: DESC }) {
      nodes {
        number title state isDraft url headRefName baseRefName updatedAt
        reviewThreads(first: 100) {
          pageInfo { hasNextPage }
          nodes { isResolved comments(first: 1) { nodes { author { login } createdAt url } } }
        }
      }
    }
  }
}`;

export async function readPullRequests({ prData, offline }, command) {
  if (!prData && offline) return { source: "offline", available: false, items: [] };
  try {
    if (prData) {
      const raw = JSON.parse(await readFile(prData, "utf8"));
      return { source: prData, available: true, items: (Array.isArray(raw) ? raw : raw.pullRequests ?? raw.items).map(normalize) };
    }
    const result = await command("gh", ["api", "graphql", "-f", "query=" + query, "-F", "owner={owner}", "-F", "repo={repo}"]);
    if (result.code !== 0) return { source: "gh unavailable", available: false, items: [] };
    const { data, errors } = JSON.parse(result.stdout);
    if (errors?.length) return { source: "GitHub query incomplete", available: false, items: [] };
    return { source: "gh", available: true, items: data.repository.pullRequests.nodes.map(normalize) };
  } catch {
    return { source: prData ? "unreadable PR fixture" : "invalid GitHub response", available: false, items: [] };
  }
}

function normalize(item) {
  return {
    number: item.number,
    title: item.title ?? "Pull request #" + item.number,
    state: item.state ?? "UNKNOWN",
    draft: Boolean(item.isDraft ?? item.draft),
    url: item.url ?? item.html_url ?? null,
    head: item.headRefName ?? item.head ?? "-",
    base: item.baseRefName ?? item.base ?? "-",
    updatedAt: item.updatedAt ?? item.updated_at ?? null,
    comments: commentsFor(item),
  };
}

function commentsFor({ comments, reviewThreads }) {
  if (typeof comments === "number") return { available: true, total: comments, addressed: 0, unaddressed: comments, threads: [] };
  if (comments) return comments;
  const nodes = reviewThreads?.nodes;
  if (reviewThreads?.pageInfo?.hasNextPage !== false || !Array.isArray(nodes) ||
      nodes.some(thread => typeof thread?.isResolved !== "boolean")) {
    return { available: false, threads: [] };
  }
  const addressed = nodes.filter(thread => thread.isResolved).length;
  const threads = nodes.map(thread => {
    const first = thread.comments?.nodes?.[0];
    return {
      addressed: thread.isResolved,
      author: first?.author?.login ?? "unknown",
      createdAt: first?.createdAt ?? null,
      url: first?.url ?? null,
    };
  });
  return { available: true, total: nodes.length, addressed, unaddressed: nodes.length - addressed, threads };
}
