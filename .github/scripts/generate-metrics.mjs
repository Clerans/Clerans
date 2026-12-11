import fs from "node:fs";
import path from "node:path";

const USERNAME = process.env.GITHUB_USERNAME || "Clerans";
const TOKEN = process.env.METRICS_TOKEN || process.env.GITHUB_TOKEN || "";
const OUT_PATH = path.resolve(process.cwd(), "assets/github-metrics.svg");

const GRAPHQL_QUERY = `
  query ($login: String!, $after: String) {
    user(login: $login) {
      contributionsCollection {
        contributionCalendar {
          totalContributions
        }
        totalCommitContributions
        totalPullRequestContributions
      }
      repositories(
        first: 100
        after: $after
        ownerAffiliations: OWNER
        isFork: false
        privacy: PUBLIC
      ) {
        totalCount
        pageInfo {
          hasNextPage
          endCursor
        }
        nodes {
          stargazerCount
        }
      }
    }
  }
`;

async function fetchGraphQLStats(username, token) {
  let after = null;
  let totalContributions = 0;
  let totalCommits = 0;
  let totalPRs = 0;
  let publicRepos = 0;
  let totalStars = 0;
  let firstPage = true;

  while (true) {
    const res = await fetch("https://api.github.com/graphql", {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
        "User-Agent": "Clerans-Profile-Metrics",
      },
      body: JSON.stringify({
        query: GRAPHQL_QUERY,
        variables: { login: username, after },
      }),
    });

    if (!res.ok) {
      throw new Error(`GitHub GraphQL error: ${res.status} ${await res.text()}`);
    }

    const json = await res.json();
    if (json.errors?.length) {
      throw new Error(`GraphQL errors: ${JSON.stringify(json.errors)}`);
    }

    const user = json.data?.user;
    if (!user) {
      throw new Error(`User "${username}" not found`);
    }

    if (firstPage) {
      totalContributions =
        user.contributionsCollection.contributionCalendar.totalContributions;
      totalCommits = user.contributionsCollection.totalCommitContributions;
      totalPRs = user.contributionsCollection.totalPullRequestContributions;
      publicRepos = user.repositories.totalCount;
      firstPage = false;
    }

    for (const repo of user.repositories.nodes || []) {
      totalStars += repo.stargazerCount || 0;
    }

    if (!user.repositories.pageInfo.hasNextPage) break;
    after = user.repositories.pageInfo.endCursor;
  }

  return {
    contributions: totalContributions,
    commits: totalCommits,
    pullRequests: totalPRs,
    publicRepos,
    stars: totalStars,
  };
}

function formatNumber(n) {
  return Number(n).toLocaleString("en-US");
}

function renderSVG(stats) {
  const cols = [
    {
      value: formatNumber(stats.contributions),
      label: "Contributions",
      sub: "last 12 months",
      x: 90,
      barX: 62,
      colClass: "c1",
      barClass: "b1",
    },
    {
      value: formatNumber(stats.commits),
      label: "Commits",
      sub: "last 12 months",
      x: 270,
      barX: 242,
      colClass: "c2",
      barClass: "b2",
    },
    {
      value: formatNumber(stats.pullRequests),
      label: "Pull requests",
      sub: "last 12 months",
      x: 450,
      barX: 422,
      colClass: "c3",
      barClass: "b3",
    },
    {
      value: formatNumber(stats.publicRepos),
      label: "Public repos",
      sub: "original work",
      x: 630,
      barX: 602,
      colClass: "c4",
      barClass: "b4",
    },
    {
      value: formatNumber(stats.stars),
      label: "Stars",
      sub: "across repos",
      x: 810,
      barX: 782,
      colClass: "c5",
      barClass: "b5",
    },
  ];

  const ariaLabel = `GitHub Metrics: ${cols
    .map((c) => `${c.value} ${c.label}`)
    .join(", ")}`;

  const columnsMarkup = cols
    .map(
      (c) => `  <!-- ${c.label} -->
  <g class="col ${c.colClass}">
    <text class="value" x="${c.x}" y="58" text-anchor="middle">${c.value}</text>
    <text class="label" x="${c.x}" y="82" text-anchor="middle">${c.label}</text>
    <text class="sub" x="${c.x}" y="100" text-anchor="middle">${c.sub}</text>
    <rect class="bar ${c.barClass}" x="${c.barX}" y="114" width="56" height="2.5" rx="1.25" />
  </g>`
    )
    .join("\n\n");

  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 136" width="100%" role="img" aria-label="${ariaLabel}">
  <defs>
    <linearGradient id="cardBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0D1117" />
      <stop offset="100%" stop-color="#161B22" />
    </linearGradient>
    <linearGradient id="accentGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#1F6FEB" />
      <stop offset="50%" stop-color="#58A6FF" />
      <stop offset="100%" stop-color="#1F6FEB" />
    </linearGradient>
    <linearGradient id="shimmer" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#58A6FF" stop-opacity="0" />
      <stop offset="50%" stop-color="#58A6FF" stop-opacity="0.12" />
      <stop offset="100%" stop-color="#58A6FF" stop-opacity="0" />
    </linearGradient>
    <style>
      .card {
        fill: url(#cardBg);
        stroke: #30363D;
        stroke-width: 1;
      }
      .divider {
        stroke: #30363D;
        stroke-width: 1;
        stroke-dasharray: 76;
        stroke-dashoffset: 76;
        animation: drawDivider 0.7s ease-out forwards;
      }
      .d1 { animation-delay: 0.25s; }
      .d2 { animation-delay: 0.35s; }
      .d3 { animation-delay: 0.45s; }
      .d4 { animation-delay: 0.55s; }

      .col {
        opacity: 0;
        transform: translateY(10px);
        animation: fadeUp 0.65s cubic-bezier(0.22, 1, 0.36, 1) forwards;
      }
      .c1 { animation-delay: 0.08s; }
      .c2 { animation-delay: 0.18s; }
      .c3 { animation-delay: 0.28s; }
      .c4 { animation-delay: 0.38s; }
      .c5 { animation-delay: 0.48s; }

      .value {
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
        font-size: 32px;
        font-weight: 700;
        fill: #F0F6FC;
        letter-spacing: -0.5px;
      }
      .label {
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
        font-size: 13px;
        font-weight: 600;
        fill: #C9D1D9;
      }
      .sub {
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
        font-size: 11px;
        font-weight: 400;
        fill: #8B949E;
      }
      .bar {
        fill: url(#accentGrad);
        transform-origin: center;
        animation: pulseBar 3.2s ease-in-out infinite;
      }
      .b1 { animation-delay: 0s; }
      .b2 { animation-delay: 0.4s; }
      .b3 { animation-delay: 0.8s; }
      .b4 { animation-delay: 1.2s; }
      .b5 { animation-delay: 1.6s; }

      .sweep {
        animation: sweepAcross 5.5s ease-in-out infinite;
      }

      @keyframes fadeUp {
        from {
          opacity: 0;
          transform: translateY(10px);
        }
        to {
          opacity: 1;
          transform: translateY(0);
        }
      }
      @keyframes drawDivider {
        to {
          stroke-dashoffset: 0;
        }
      }
      @keyframes pulseBar {
        0%, 100% {
          opacity: 0.35;
        }
        50% {
          opacity: 0.95;
        }
      }
      @keyframes sweepAcross {
        0% {
          transform: translateX(-320px);
        }
        55%, 100% {
          transform: translateX(960px);
        }
      }
    </style>
    <clipPath id="cardClip">
      <rect x="1" y="1" width="898" height="134" rx="12" ry="12" />
    </clipPath>
  </defs>

  <!-- Outer Card -->
  <rect class="card" x="1" y="1" width="898" height="134" rx="12" ry="12" />

  <!-- Subtle ambient shimmer sweep -->
  <g clip-path="url(#cardClip)">
    <rect class="sweep" x="0" y="0" width="260" height="136" fill="url(#shimmer)" />
  </g>

  <!-- Vertical Dividers -->
  <line class="divider d1" x1="180" y1="30" x2="180" y2="106" />
  <line class="divider d2" x1="360" y1="30" x2="360" y2="106" />
  <line class="divider d3" x1="540" y1="30" x2="540" y2="106" />
  <line class="divider d4" x1="720" y1="30" x2="720" y2="106" />

${columnsMarkup}
</svg>
`;
}

async function main() {
  if (!TOKEN) {
    throw new Error("GITHUB_TOKEN or METRICS_TOKEN is required to query GitHub GraphQL API.");
  }

  const stats = await fetchGraphQLStats(USERNAME, TOKEN);
  const svg = renderSVG(stats);
  fs.mkdirSync(path.dirname(OUT_PATH), { recursive: true });
  fs.writeFileSync(OUT_PATH, svg, "utf8");
  console.log(`Updated ${OUT_PATH} for @${USERNAME}:`, stats);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
