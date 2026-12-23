import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, describe, test } from "node:test";
import { fileURLToPath } from "node:url";

import { refuseReviewSecrets, secretKinds } from "./outgoing-secrets.mjs";
import { postReply, postReview } from "./post-review.mjs";

const script = fileURLToPath(new URL("./post-review.mjs", import.meta.url));
const scratch = mkdtempSync(join(tmpdir(), "outgoing-secrets-test-"));
after(() => rmSync(scratch, { force: true, recursive: true }));

const sha = "0123456789abcdef0123456789abcdef01234567";
const mixed = (length) => "a1B2".repeat(Math.ceil(length / 4)).slice(0, length);
const hex = (length) => "0a1b2c3d".repeat(Math.ceil(length / 8)).slice(0, length);
const uuid = "550e8400-e29b-41d4-a716-446655440000";
const basic = (login) => `Authorization: Basic ${Buffer.from(login).toString("base64")}`;
const pemHeader = (type = "", block = "") => `-----BEGIN ${type}PRIVATE KEY${block}-----`;
const pem = (type, lineBreak = "\n") => [pemHeader(type), mixed(64), mixed(64), pemHeader(type).replace("BEGIN", "END")].join(lineBreak);
const login = (scheme, user, password, address) => `${scheme}://${user}:${password}@${address}`;
const jwt = `eyJ${mixed(20)}.eyJ${mixed(30)}.${mixed(43)}`;
const secrets = {
  "AWS access key": [`AKIA${"B2C3".repeat(4)}`, `ASIA${"B2C3".repeat(4)}`, `aws_secret_access_key = "${mixed(40)}"`, `"SecretAccessKey": "${mixed(39)}/"`],
  "Azure access key": [`AccountName=acme;AccountKey=${mixed(86)}==;EndpointSuffix=core.windows.net`, `SharedAccessKeyName=root;SharedAccessKey=${mixed(43)}=`],
  "Anthropic or OpenAI key": [`sk-ant-api03-${mixed(95)}`, `sk-proj-${mixed(60)}`, `sk-${mixed(48)}`, `sk-${sha}`],
  "Basic authorization header": [basic("alice:hunter2pass"), basic("api:contrase\u00f1a9"), basic("k3y9f8e7d6c5b4a3:"), `"Authorization": "${basic("app:s3cr3t").slice(15)}"`],
  "Bearer authorization header": [`Authorization: Bearer ${mixed(40)}`, `"authorization": "Bearer ${uuid}"`, `headers.set("Authorization", "Bearer ${mixed(24)}")`],
  "DigitalOcean token": [`dop_v1_${hex(64)}`, `doo_v1_${hex(64)}`],
  "GitHub token": [`ghp_${"A".repeat(36)}`, `ghs_${mixed(36)}`, `github_pat_11${mixed(20)}_${mixed(59)}`, `TOKEN_gho_${mixed(36)}`],
  "GitLab token": [`glpat-${mixed(20)}`, `glpat-${mixed(27)}.01.${mixed(9)}`],
  "Google key": [`AIza${"B".repeat(35)}`, `GOCSPX-${mixed(28)}`, `ya29.${mixed(60)}`],
  "Hugging Face token": [`hf_${mixed(34)}`],
  JWT: [jwt, `ghs_123456_${jwt}`],
  "Linear key": [`lin_api_${mixed(40)}`],
  "SendGrid key": [`SG.${mixed(22)}.${mixed(43)}`],
  "Shopify token": [`shpat_${hex(32)}`, `shpss_${hex(32)}`],
  "Slack token": [`xoxb-1234567890-${mixed(24)}`, `xapp-1-A01-${mixed(24)}`, `https://hooks.slack.com/services/T000/B000/${mixed(24)}`],
  "Stripe key": [`sk_live_51${mixed(97)}`, `rk_live_${mixed(24)}`],
  "URL credentials": [
    login("https", "alice", "hunter2pass", "example.com/repo.git"),
    login("postgres", "app", "p#ss?word", "db.internal:5432/app"),
    login("https", sha, "x-oauth-basic", "github.com/acme/web"),
    login("redis", "", "s3cr3t-value", "cache.internal"),
    login("https", "alice", "$ecret9pass", "db.internal"),
    login("postgres", "postgres", "postgres", "db.internal/app"),
    login("postgres", "app", "s3cr3t9value", "db/app"),
    login("amqp", "app", "s3cr3t9value", "db.example.com"),
  ],
  "assigned key": [`api_key: "${mixed(40)}"`, `DD_API_KEY=${hex(32)}`, `datadogApiKey: "${hex(32)}"`, `clientSecret = '${mixed(32)}'`, `SECRET_KEY_BASE=${hex(128)}`, `X-Api-Key: ${mixed(32)}`],
  "npm token": [`npm_${mixed(36)}`, `//registry.npmjs.org/:_authToken=${uuid}`, `_authToken="${mixed(20)}.${mixed(20)}"`],
  "private key": [
    ...["RSA ", "OPENSSH ", "EC ", "ENCRYPTED ", ""].map((type) => pem(type)),
    ...["\\n", "\\\\n", " ", "", "\r\n", "\n+    ", "\n  > ", '\\n" +\n        "', "',\n  '"].map((lineBreak) => pem("RSA ", lineBreak)),
    `${pemHeader("RSA ")}\nProc-Type: 4,ENCRYPTED\nDEK-Info: AES-128-CBC,${hex(32)}\n\n${mixed(64)}`,
    `${pemHeader("RSA ")}\\nProc-Type: 4,ENCRYPTED\\nDEK-Info: AES-128-CBC,${hex(32)}\\n\\n${mixed(64)}`,
    `${pemHeader("PGP ", " BLOCK")}\nVersion: GnuPG v2.0.22 (GNU/Linux)\n\n${mixed(64)}`,
  ],
};
const samples = Object.entries(secrets).flatMap(([kind, values]) => values.map((value) => ({ kind, value })));

describe("secretKinds", () => {
  samples.forEach(({ kind, value }, index) => {
    test(`sample ${index + 1} is a ${kind}, in prose, quotes, and code`, () => {
      [`use ${value} here`, `key: '${value}'`, `\`\`\`suggestion\nconst key = "${value}";\n\`\`\``].forEach((text) => {
        assert.deepEqual(secretKinds(text), [kind]);
      });
    });
  });

  test("a real value beside a placeholder, or with a placeholder word stuck to it, still counts", () => {
    assert.deepEqual(secretKinds(`ghp_${"x".repeat(36)} then ghp_${mixed(36)}`), ["GitHub token"]);
    assert.deepEqual(secretKinds(`sk-ant-api03-${mixed(95)}-example`), ["Anthropic or OpenAI key"]);
  });

  const harmless = {
    "a commit SHA": `fixed in ${sha}`,
    "a SHA-256 digest": `sha256:${sha}${sha.slice(0, 24)}`,
    "a UUID": uuid,
    "a hash behind a word ending in sk": `task-${sha} and disk-${sha}`,
    "an integrity hash": "sha512-9Yk2Aa+eyJ4/AIza+ghp/AKIA0==",
    "a PR comment link": "https://github.com/acme/web/pull/42#discussion_r123456789",
    "a port with an email in the query": "http://localhost:3000?email=a@b.com and http://localhost:3000/@scope/pkg",
    "an SSH remote": "ssh://git@github.com/acme/web.git and git@github.com:acme/web.git",
    "a user name in a URL": "https://alice@example.com/x",
    "a CSS class": "sk-chasing-dot-wrapper-container-large and sk-heading-level-2-container-wide",
    "a code identifier": "npm_config_registry_with_a_very_long_name_here, hf_hub_download, github_pat_secret_name_in_workflow",
    "a public key header": "-----BEGIN PUBLIC KEY----- -----BEGIN CERTIFICATE-----",
    "a prefix in prose": "tokens start with ghp_, xoxb-, AKIA, npm_, hf_, AIza, or sk-ant-",
    "a newer prefix in prose": "rotate any sk_live_, rk_live_, glpat-, SG., shpat_, dop_v1_, lin_api_, _authToken=, AccountKey=, or Authorization: Bearer value",
    "a prefix in an identifier": ["sk_live", "_key_from_stripe_dashboard_settings glpat", "-token-from-the-ci-settings-page lin_api", "_key_for_the_billing_workspace_sync_job"].join(""),
    "a prefix test": 'key.startsWith("sk_live_") || token.startsWith("glpat-") || /^dop_v1_[a-f0-9]{64}$/.test(token)',
    "an npm token slot": "//registry.npmjs.org/:_authToken=${NPM_TOKEN} and _authToken=<your-token> and _authToken=$NODE_AUTH_TOKEN",
    "the storage emulator key": `AccountName=devstoreaccount1;AccountKey=${mixed(86)}==`,
    "an authorization slot": 'Authorization: Bearer ${token} Authorization: Bearer <token> "Authorization": "Bearer " + accessTokenForBillingV2 -H "Authorization: Bearer $GITHUB_TOKEN"',
    "an authorization mention": "Authorization: Basic authentication is off; Authorization: Bearer authentication-with-refresh-tokens; authorization: basic credentials",
    "a Basic placeholder": basic("user:password"),
    "a private key header": `a key starting with ${pemHeader("RSA ")} falls through to the throw at L40, see ${sha}`,
    "a private key header in code": `if (pem.startsWith("${pemHeader()}")) {\n  return importPkcs8PrivateKeyFromPemEncodedStringOrThrow2(pem);\n}`,
    "an elided private key": `${pemHeader()}\n...\n${pemHeader().replace("BEGIN", "END")} and ${pemHeader("RSA ")}\nMIIEpAIBAAKCAQEA...`,
    "an AWS secret from a function": "secretAccessKey: getSecretAccessKeyFromParameterStoreForBilling()",
    "an AWS secret from a 40-character function": "secretAccessKey: getSecretAccessKeyFromParameterStoreFor2()",
    "an AWS secret from a property": "secretAccessKey: credentialsProviderForBillingServiceProduction.secretAccessKey",
    "an AWS secrets path": "AWS_SECRET_ACCESS_KEY=/aws/reference/secretsmanager/production/billing/key",
    "a 40-character AWS secrets path": "AWS_SECRET_ACCESS_KEY=/aws/reference/secretsmanager/prod/key12",
    "an assigned slot": 'api_key: "${API_KEY}" apiKey: process.env.BILLING_PROVIDER_API_KEY_V2 API_KEY=your-api-key client_secret: "<client secret>"',
    "a key from a function": "apiKey: getApiKeyFromParameterStoreForBillingV2() and apiKey: billingProviderConfigurationForTenantV2.apiKey",
    "a key name in prose": `the api key: see ${uuid}; cacheKey: "${sha}", idempotencyKey: "${uuid}", nextToken: "${mixed(40)}"`,
    "a human password, which cannot be told from a fixture": 'DB_PASSWORD=changeme123 password: "Password123!"',
    "the AWS documentation keys": "AKIAIOSFODNN7EXAMPLE aws_secret_access_key = wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
    "crossed-out tokens": `ghp_${"x".repeat(36)} AKIA${"X".repeat(16)} AIza${"x".repeat(35)} sk-ant-api03-${"x".repeat(40)} npm_${"X".repeat(36)}`,
    "Slack documentation tokens": `xoxb-your-token-here xoxb-123456789012-1234567890123-${"x".repeat(24)} https://hooks.slack.com/services/T00000000/B00000000/${"X".repeat(24)}`,
    "elided keys": "sk-ant-api03-... and sk-ant-your-key-goes-here-please",
    "placeholder URL passwords": "https://user:password@example.com https://<user>:<token>@github.com https://x:xxxx@h https://x:***@h https://me:your-password@h https://u:[REDACTED]@h",
    "template URL passwords": "https://${USER}:${TOKEN}@github.com https://x-access-token:$GH_TOKEN@github.com postgres://{user}:{password}@{host}/db",
    "a local default login": login("postgres", "postgres", "postgres", "localhost:5432/app"),
    "a default login on a container host": [["postgres", "db:5432/app"], ["guest", "rabbitmq"], ["root", "mysql"], ["test", "my-postgres_1"]]
      .map(([word, address]) => login("amqp", word, word, address))
      .join(" "),
    "a default login on a reserved host": ["db.example.com", "example.org", "api.test"].map((address) => login("https", "admin", "admin", address)).join(" "),
    "a metasyntactic login": login("https", "foo", "bar", "example.com"),
    "a Ruby slot": "postgres://user:#{password}@host/db",
    "a Python slot": "postgres://user:%(password)s@host/db",
    "a lowercase variable": "https://oauth2:$token@gitlab.com/x https://x:$github_token@github.com postgres://$user:$dbPassword@$host",
  };
  Object.entries(harmless).forEach(([name, text]) => {
    test(`${name} is not a secret, bare or wrapped`, () => {
      [text, `\`${text}\``, `"${text}"`, `(${text}).`].forEach((written) => assert.deepEqual(secretKinds(written), [], written));
    });
  });

  const megabyte = 1024 * 1024;
  const header = pemHeader();
  const repeated = [
    "a.", "x", " ", "\\n", "your-", "-eyJ", "_eyJa", "-eyJaaaaaaaa.", "://a:", "://a:b", "://a:$a_", "sk-ant-", "sk_live_", "xoxb-", "glpat-", "SG.",
    "SG.aaaaaaaaaaaaaaaaaaaaaa.", "shpat_", "dop_v1_", "lin_api_", "github_pat_", "_authToken=", "_authToken=a-", "AccountKey=", "AccountKey=aaaa",
    "authorization", "Authorization: Bearer ", "Authorization: Bearer a-", "Authorization: Basic aaaaaaaa", "secret_access_key", "secretAccessKey=aA1",
    "api_key", "api_key=", "api_key=aA", "-----BEGIN ", "-----BEGIN RSA ", "RSA ", header, `${header}\\n`, `${header}${"+".repeat(200)}`, `${header}\nAaa: `, "Aaa: \n",
  ];
  const trailing = [
    [header, " "], [header, "\\n"], [`${header}\n`, "Aaa: a\n"], [`${header}\nAaa: `, "a"], ["://a:", "$a_"], ["://a:$", "a_"], ["://a:", "("], ["://", "a"],
    ["Authorization: Basic ", "a"], ["Authorization: Bearer ", "a"], ["_authToken=", "a"], ["api_key=", "a"], ["eyJ", "a"], ["sk-", "a"],
  ];
  test("a megabyte is scanned quickly, whatever it repeats", () => {
    const texts = [...repeated.map((unit) => ["", unit]), ...trailing];
    texts.forEach(([start, unit]) => {
      const text = `${start}${unit.repeat(Math.ceil(megabyte / unit.length))}@h`;
      const startedAt = performance.now();
      secretKinds(text);
      const elapsedMs = performance.now() - startedAt;
      assert.ok(elapsedMs < 2000, `${JSON.stringify([start, unit])} took ${Math.round(elapsedMs)} ms`);
    });
  });
});

const head = "a".repeat(40);
const prUrl = "https://github.com/acme/web/pull/42";
const meta = { url: prUrl, headRefOid: head };
const diffText = ["diff --git a/src/app.ts b/src/app.ts", "--- a/src/app.ts", "+++ b/src/app.ts", "@@ -1 +1,2 @@", " one", "+two", ""].join("\n");
const value = `ghp_${mixed(36)}`;
const comment = (overrides = {}) => ({ path: "src/app.ts", line: 2, severity: "bug", evidence: "ran it", body: "this drops the token", ...overrides });
const neverCalled = () => assert.fail("gh was called");

const refusedWithoutValue = (place) => (error) => {
  assert.equal(error.code, 2);
  assert.match(error.message, /^refused: /);
  assert.match(error.message, /GitHub token/);
  assert.match(error.message, place);
  assert.equal(error.message.includes(value), false);
  assert.equal(error.payload, undefined);
  return true;
};

describe("postReview and postReply refuse a secret before any gh call", () => {
  const cases = {
    "the review body": { findings: { body: `see ${value}` }, place: /in the review body \(/ },
    "an inline comment": { findings: { body: "notes", comments: [comment(), comment({ body: `see ${value}` })] }, place: /comment 2 at src\/app\.ts:2 \(/ },
    "a suggestion": { findings: { body: "notes", comments: [comment({ suggestion: `const a = "${value}";` })] }, place: /comment 1/ },
    "a comment outside the diff": { findings: { body: "notes", comments: [comment({ line: 90, body: value })] }, place: /comment 1 at src\/app\.ts:90 \(/ },
    "an inline comment numbered after one outside the diff": {
      findings: { body: "notes", comments: [comment({ line: 90 }), comment({ body: value })] },
      place: /comment 2/,
    },
  };
  for (const dryRun of [false, true]) {
    const mode = dryRun ? "dry run" : "post";
    Object.entries(cases).forEach(([name, { findings, place }]) => {
      test(`${mode}: ${name}`, () => {
        assert.throws(() => postReview({ meta, diffText, findings, realms: ["acme"], dryRun, gh: neverCalled }), refusedWithoutValue(place));
      });
    });
    test(`${mode}: a reply`, () => {
      const options = { prUrl, commentId: "7", kind: "issue", body: `see ${value}`, realms: ["acme"], dryRun, gh: neverCalled };
      assert.throws(() => postReply(options), refusedWithoutValue(/the reply body/));
    });
  }

  const refusalFor = (findings) => {
    try {
      postReview({ meta, diffText, findings, realms: ["acme"], dryRun: true, gh: neverCalled });
    } catch (error) {
      assert.equal(error.code, 2);
      return error.message;
    }
    return assert.fail("not refused");
  };

  test("one run names every offending comment, inline or folded, and only those", () => {
    const findings = {
      body: "notes",
      comments: [
        comment(),
        comment({ body: `see ${value}` }),
        comment({ start_line: 88, line: 90, body: "outside", suggestion: `a = "${value}"\nb = "${jwt}"` }),
        comment({ line: 91 }),
        comment({ path: "src/db.ts", line: 7, body: secrets["URL credentials"][0] }),
      ],
    };
    assert.equal(
      refusalFor(findings),
      "refused: likely secret in comment 2 at src/app.ts:2 (GitHub token), comment 3 at src/app.ts:88-90 (GitHub token, JWT), " +
        "comment 5 at src/db.ts:7 (URL credentials); no value is shown and nothing was posted",
    );
    const rest = { ...findings, comments: findings.comments.filter((_, index) => ![1, 2, 4].includes(index)) };
    assert.equal(postReview({ meta, diffText, findings: rest, realms: ["acme"], dryRun: true, gh: neverCalled }).payload.comments.length, 1);
  });

  test("the review body is named only for its own text", () => {
    assert.match(refusalFor({ body: `see ${value}`, comments: [comment({ line: 90, body: jwt })] }), /in the review body \(GitHub token\), comment 1 at src\/app\.ts:90 \(JWT\);/);
  });

  test("a path that holds the secret is not printed", () => {
    const message = refusalFor({ body: "notes", comments: [comment({ path: `src/${value}.ts` })] });
    assert.match(message, /in comment 1 at a path not shown \(GitHub token\);/);
    assert.equal(message.includes(value), false);
  });

  test("text that only the assembled review holds is refused too", () => {
    const findings = { body: "notes", comments: [] };
    const assembled = { findings, inline: [], payload: { body: `notes ${value}`, comments: [] } };
    assert.throws(() => refuseReviewSecrets(assembled), refusedWithoutValue(/in the assembled review body \(/));
  });

  test("a secret kept in evidence, which is never posted, does not block the review", () => {
    const findings = { body: "notes", comments: [comment({ evidence: `the diff adds ${value}` })] };
    assert.equal(postReview({ meta, diffText, findings, realms: ["acme"], dryRun: true, gh: neverCalled }).posted, false);
  });
});

describe("command line", () => {
  const write = (name, content) => {
    const path = join(scratch, name);
    writeFileSync(path, content);
    return path;
  };
  const cli = (args) => spawnSync(process.execPath, [script, ...args, "--realm", "acme"], { encoding: "utf8", env: { ...process.env, PATH: scratch } });
  const findingsPath = write("findings.json", JSON.stringify({ body: "notes", comments: [comment({ body: value })] }));
  const commands = {
    post: ["post", "--meta", write("pr.json", JSON.stringify(meta)), "--diff", write("pr.diff", diffText), "--findings", findingsPath],
    reply: ["reply", "--pr", prUrl, "--comment", "7", "--kind", "issue", "--body-file", write("body.md", `see ${value}\n`)],
  };

  for (const [name, args] of Object.entries(commands)) {
    for (const flags of [[], ["--dry-run"]]) {
      test([name, ...flags, "exits 2 and prints the value nowhere"].join(" "), () => {
        const result = cli([...args, ...flags]);
        assert.equal(result.status, 2, result.stderr);
        assert.match(result.stderr, /refused: .*GitHub token/);
        assert.equal(`${result.stdout}${result.stderr}`.includes(value), false);
      });
    }
  }
});
