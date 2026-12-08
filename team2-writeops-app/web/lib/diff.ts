// Word diff for the "Changes" view (Step 11.4): what did the journalist change in the AI draft?
//
// Classic method: the Longest Common Subsequence (LCS) of the two word lists.
//   words in both texts (in the same order)  -> "same"
//   words only in the old text                -> "removed"  (shown struck through, red)
//   words only in the new text                -> "added"    (shown underlined, green)
// Spaces and line breaks are kept as their own pieces, so the text keeps its paragraphs.
// A news article is ~600 words -> 600 x 600 table = fast enough in the browser.

export type DiffPart = { kind: "same" | "added" | "removed"; text: string };

export function wordDiff(before: string, after: string): DiffPart[] {
  const a = before.split(/(\s+)/);
  const b = after.split(/(\s+)/);

  // lcs[i][j] = length of the LCS of a[i..] and b[j..]  (filled from the end)
  const lcs: number[][] = Array.from({ length: a.length + 1 }, () => new Array(b.length + 1).fill(0));
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      lcs[i][j] = a[i] === b[j] ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1]);
    }
  }

  // walk the table from the start and write down each piece
  const parts: DiffPart[] = [];
  const push = (kind: DiffPart["kind"], text: string) => {
    const last = parts[parts.length - 1];
    if (last && last.kind === kind) last.text += text;   // join neighbours of the same kind
    else parts.push({ kind, text });
  };
  let i = 0;
  let j = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) { push("same", a[i]); i++; j++; }
    else if (lcs[i + 1][j] >= lcs[i][j + 1]) push("removed", a[i++]);
    else push("added", b[j++]);
  }
  while (i < a.length) push("removed", a[i++]);
  while (j < b.length) push("added", b[j++]);
  return parts;
}
