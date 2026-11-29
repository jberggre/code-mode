# Mascot asset provenance

These files are used by the optional **CLI mascots** display mode. CodeMode is
an unofficial widget and is not affiliated with or endorsed by any provider.

## Claude — Clawd (official art)

Claude's character is **Clawd**, Anthropic's official mascot for Claude Code.

- `../clawd/clawd-sheet.png` — six 24×16 frames extracted from the official
  `Clawd-Pointing.gif` at
  <https://claude.ai/images/clawd/core/Clawd-Pointing.gif>. Frames used: 0
  (idle), 9 (blink), 18 and 24 (pointing), 30 and 33 (closed eyes). The
  closed-eye frame is used for the sleeping state; the artwork itself is not
  redrawn.
- The sheet is a lossless nearest-neighbour reduction of Anthropic's 50× pixel
  grid to 24×16, so it stays pixel-aligned at widget size.
- Clawd and the artwork are © Anthropic. Used here to identify Claude in a
  personal usage widget.

## Freebuff — Buffy (official character design)

Buffy is Freebuff's official green, headband-wearing character. Freebuff has
published Buffy on clothing and merchandise but does not currently publish a
clean sprite sheet or transparent character PNG. The 30×20 Buffy in
`app/mascots.py` is therefore a hand-drawn pixel reduction of the official
character design, not an unrelated invented mascot.

Official references:

- <https://freebuff.com/store/buffy-on-the-run-shirt>
- <https://freebuff.com/store/buffy-motivational-shirt>
- <https://freebuff.com/store/buffy-hello-world-shirt>
- <https://freebuff.com/store/buffy-on-fire-t-shirt>

The design keeps Buffy's pale green capsule body, white headband, large dark
eyes, white gloves and feet, and orange flame. Buffy is © Freebuff/Codebuff.

## GitHub Copilot — original character

GitHub's brand toolkit says the Copilot mascot head was retired in early 2026
and that existing mascot imagery should not be reused:

- <https://brand.github.com/brand-identity/copilot>

CodeMode therefore does **not** use the old Copilot mascot. GitHub Copilot is
represented by an original purple rocket drawn on the same pixel grid.

## Google Antigravity, OpenAI Codex and Cursor — original characters

These products do not expose a single usable official mascot/sprite set for
this purpose. Their characters are original:

- Google Antigravity: a small astronaut with a blue visor and four tiny
  Google-coloured chest lights (not the Google logo).
- OpenAI Codex: a green terminal creature with a screen face and prompt.
- Cursor: a blue pointer with eyes.

All original characters are drawn in code on a 30×20 pixel grid. No provider
logos, wordmarks or retired mascot imagery are included.
