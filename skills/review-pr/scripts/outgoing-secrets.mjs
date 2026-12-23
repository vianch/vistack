import { refuse } from "./review-error.mjs";
import { commentLocation } from "./review-payload.mjs";

const patternWithFlags = (flags, bodies) => new RegExp(`(?<![A-Za-z0-9])(?:${bodies.join("|")})`, flags);
const tokenPattern = (...bodies) => patternWithFlags("g", bodies);
const anyCasePattern = (...bodies) => patternWithFlags("gi", bodies);

const mixesCaseAndDigits = String.raw`(?=[A-Za-z0-9/+]{0,200}\d)(?=[A-Za-z0-9/+]{0,200}[a-z])(?=[A-Za-z0-9/+]{0,200}[A-Z])`;
const notCalledOrRead = String.raw`(?!\(|\.\w)`;
const assignment = String.raw`["'\x60\\]{0,2}\s{0,4}(?:=>|[:=,])\s{0,4}["'\x60\\]{0,2}`;
const authorization = (scheme) => String.raw`authorization${assignment}${scheme}\s{1,4}`;

const pemHeader = "-----BEGIN (?:[A-Z0-9]{1,20} ){0,3}PRIVATE KEY(?: BLOCK)?-----";
const betweenPemLines = String.raw`(?:\\[nr]|[^A-Za-z0-9]){0,200}`;
const pemFields = String.raw`(?:[A-Z][A-Za-z-]{2,20}: [^\\\n]{0,200}(?:\\[nr]|\n)${betweenPemLines}){0,4}`;

const tokenKinds = {
  "AWS access key": new RegExp(
    [
      "(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Za-z0-9])",
      String.raw`(?:secret_access_key|SECRET_ACCESS_KEY|[Ss]ecretAccessKey)["'\s:=]{1,6}${mixesCaseAndDigits}[A-Za-z0-9/+]{40}(?![A-Za-z0-9/+=])${notCalledOrRead}`,
    ].join("|"),
    "g",
  ),
  "Anthropic or OpenAI key": tokenPattern(
    String.raw`sk-(?:ant|proj|svcacct|admin)-(?=[\w-]{0,200}\d)[\w-]{20,}`,
    String.raw`sk-(?=[A-Za-z0-9]{0,200}\d)[A-Za-z0-9]{20,}`,
  ),
  "Azure access key": tokenPattern("(?<!devstoreaccount1;)(?:Account|SharedAccess)Key=[A-Za-z0-9+/]{40,}"),
  "Bearer authorization header": anyCasePattern(String.raw`${authorization("Bearer")}(?=[\w.~+/-]{0,200}\d)[\w.~+/-]{20,}`),
  "DigitalOcean token": tokenPattern("do[opr]_v1_[a-f0-9]{64}"),
  "GitHub token": tokenPattern("gh[pousr]_[A-Za-z0-9]{36,}", String.raw`github_pat_(?=\w{0,200}\d)\w{22,}`),
  "GitLab token": tokenPattern(String.raw`glpat-(?=[\w-]{0,200}[0-9A-Z])[\w-]{20,}`),
  "Google key": tokenPattern(String.raw`AIza[\w-]{35}`, String.raw`GOCSPX-[\w-]{28}`, String.raw`ya29\.[\w-]{20,}`),
  "Hugging Face token": tokenPattern("hf_[A-Za-z0-9]{30,}"),
  JWT: tokenPattern(String.raw`eyJ(?:(?![_-]eyJ)[\w-]){8,4000}\.[\w-]{8,}\.[\w-]*`),
  "Linear key": tokenPattern("lin_api_[A-Za-z0-9]{40}"),
  "SendGrid key": tokenPattern(String.raw`SG\.[\w-]{22}\.[\w-]{43}`),
  "Shopify token": tokenPattern("shp(?:at|ca|pa|ss)_[A-Fa-f0-9]{32}"),
  "Slack token": tokenPattern(
    String.raw`xox[a-z]-(?=[\w%+/=-]{0,200}\d)(?=[\d-]{0,200}[A-Za-z])[\w%+/=-]{10,}`,
    String.raw`xapp-\d-[A-Za-z0-9-]{10,}`,
    String.raw`https://hooks\.slack\.com/(?:services|workflows|triggers)/[A-Z0-9]{1,20}/[A-Z0-9]{1,20}/[A-Za-z0-9/]{16,}`,
  ),
  "Stripe key": tokenPattern("[rs]k_live_[A-Za-z0-9]{24,}"),
  "assigned key": new RegExp(
    String.raw`(?:api[_-]?key|client[_-]?secret|secret[_-]?key(?:_base)?|(?:access|auth|refresh)[_-]?token|password|passwd|pwd)${assignment}(?=[a-z0-9]{0,200}\d)(?=[a-z0-9]{0,200}[a-z])[a-z0-9]{32,}(?![a-z0-9])${notCalledOrRead}`,
    "gi",
  ),
  "npm token": tokenPattern("npm_[A-Za-z0-9]{36}", String.raw`_authToken\s{0,4}=\s{0,4}["']?(?=[\w.+/=-]{0,200}\d)[\w.+/=-]{20,}`),
  "private key": new RegExp(`${pemHeader}${betweenPemLines}${pemFields}(?=[A-Za-z0-9])${mixesCaseAndDigits}[A-Za-z0-9+/]{40,}`, "g"),
};

const placeholderText = /example|placeholder|redacted|your[-_]|x{6,}|\*{3,}|\.{3,}|…/gi;

const urlCredentials = /:\/\/(?<user>[^\s/?#:@]*):(?!\d{1,5}[?#])(?<password>[^\s/@]+)@(?<host>\[::1\]|[^\s/?#:@"'`<>()[\]{},;]*)/g;
const basicCredentials = anyCasePattern(`${authorization("Basic")}(?<encoded>[a-z0-9+/]{8,}={0,2})`);
const decodedLogin = /^(?<user>[^\p{Cc}\ufffd:]*):(?<password>[^\p{Cc}\ufffd]*)$/u;

const placeholderWord = /^(?:(?:my|db|api|access|auth)?[-_]?(?:pass|passw(?:or)?d|pwd|secret|token|key)|foo|bar|baz|qux|x{3,})?$/i;
const templateSlot = /^(?:[$#]?[{(].*[)}]|%\(\w+\)s|\$[A-Z_][A-Z0-9_]*|<.*>|\[.*\]|%\w)$/;
const credentialVariable = /^\$(?:(?:[A-Za-z]+_)*(?:pass|passw(?:or)?d|pwd|secret|token|key)|[a-z]+(?:Pass|Passw(?:or)?d|Pwd|Secret|Token|Key))$/;
const loopbackHost = /^(?:localhost|127\.\d{1,3}\.\d{1,3}\.\d{1,3}|\[::1\])$/i;
const singleLabelHost = /^[a-z0-9][\w-]*\.?$/i;
const reservedHost = /(?:^|\.)(?:example\.(?:com|net|org)|example|invalid|localhost|test)\.?$/i;
const defaultLoginHosts = [loopbackHost, singleLabelHost, reservedHost];

const holdsToken = (text, pattern) => [...text.matchAll(pattern)].some(([match]) => match.replace(placeholderText, "").search(pattern) !== -1);

const isPlaceholderLogin = ({ host, password, user }) =>
  [templateSlot, credentialVariable].some((slot) => slot.test(password)) ||
  placeholderWord.test(password.replace(placeholderText, "")) ||
  (user === password && defaultLoginHosts.some((hosts) => hosts.test(host)));

const holdsUrlLogin = (text) => [...text.matchAll(urlCredentials)].some(({ groups }) => !isPlaceholderLogin(groups));

const holdsBasicLogin = (text) =>
  [...text.matchAll(basicCredentials)]
    .map(({ groups }) => Buffer.from(groups.encoded, "base64").toString().match(decodedLogin))
    .some((login) => login !== null && !isPlaceholderLogin({ host: "", password: login.groups.password || login.groups.user }));

const detectors = {
  ...Object.fromEntries(Object.entries(tokenKinds).map(([kind, pattern]) => [kind, (text) => holdsToken(text, pattern)])),
  "Basic authorization header": holdsBasicLogin,
  "URL credentials": holdsUrlLogin,
};

export const secretKinds = (text) => Object.keys(detectors).filter((kind) => detectors[kind](text));

export const refuseSecrets = (textByPlace) => {
  const found = textByPlace.map(([place, text]) => [place, secretKinds(text)]).filter(([, kinds]) => kinds.length);
  if (!found.length) return;
  const places = found.map(([place, kinds]) => `${place} (${kinds.join(", ")})`).join(", ");
  throw refuse(`likely secret in ${places}; no value is shown and nothing was posted`);
};

const printableLocation = (comment) => (secretKinds(commentLocation(comment)).length ? "a path not shown" : commentLocation(comment));

const foldedText = (comment) => [commentLocation(comment), comment.body, comment.suggestion ?? ""].join("\n");

export const refuseReviewSecrets = ({ findings, inline, payload }) => {
  const postedText = (comment) => payload.comments[inline.indexOf(comment)]?.body ?? foldedText(comment);
  const comments = findings.comments.map((comment, index) => [`comment ${index + 1} at ${printableLocation(comment)}`, postedText(comment)]);
  refuseSecrets([["the review body", findings.body], ...comments]);
  refuseSecrets([["the assembled review body", payload.body]]);
};
