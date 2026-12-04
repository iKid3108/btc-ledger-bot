# BTC Ledger — Strategy

## Idea

Ride the trend, don't scalp the noise. The practice window (1–4 Dec) showed
all three BTC-quoted ratios drifting up 700–1000 bps over three days, while
dip-buying mean reversion earned only 0–25 bps per round trip — below the
~60 bps round-trip fee. So this bot buys breakouts and holds them with a
wide trailing stop, trading rarely: three entries, three fills, no exits
on the practice window. The score is final BTC times (1 − worst drawdown),
so the wide stop and the small number of trades both serve the same goal:
stay in the drift, pay the fee as seldom as possible, and only step out
on a real reversal.

## Entry (per asset, independently)

Buy a fixed slice — 33% of total holdings — when all of these hold:

1. The close is at least 20 bps above its 32-bar (8 h) average: the ratio
   has broken out above its recent range.
2. The latest bar turns up (close above the previous close): the breakout
   is still moving, not stalling.
3. The trend filter agrees: the 16-bar average is above the 48-bar
   average, so the breakout happens inside an uptrend.
4. No position in that asset is already open, no order for it is pending,
   the re-buy cooldown after its last sell has expired, and the window is
   not in its last 8 bars (a late entry would be force-closed at the end
   after paying two fees).

One position per asset at a time; 33% per entry means at most ~99% of the
ledger is invested, spread across three assets.

## Exit (per asset)

Sell the whole position (100%) on the first of:

- **Trailing stop:** close falls 500 bps below the highest close since
  entry. The peak starts at the entry price, so this also acts as a stop
  loss on a trade that never goes up. 500 bps is wide on purpose: the
  ratios' own worst pullbacks in the practice window were 181–473 bps,
  so a 500 bps trail lets the bot sit through normal pullbacks and only
  exits on a genuine reversal.
- **Max hold:** 288 bars — effectively never, since the window is 288
  bars. The final forced close-out at the latest close is the normal
  exit; there is no take-profit target (a target would cut the drift
  short and force a fee-paying re-entry).

A sell decided on one bar fills at the next bar's open, so every exit
gives back roughly one bar of drift plus the 0.3% fee.

## Fallback (prize-eligibility guard)

An entry with no filled trade ranks below every entry that traded and
takes no prize. If nothing has filled by bar 200, the bot relaxes the
entry to the first dip + uptick on any asset, trend filter aside, so it
still clears the one-trade bar in a flat or falling window. This never
fired on the practice window (entries fill around bar 32–48); it exists
only for a regime the practice data never showed.

## Risk controls

- No averaging down: a falling ratio gets no new money until it breaks
  out above its average and the trend filter agrees again.
- A 4-bar cooldown after every sell stops the bot re-buying straight
  into the same move that just stopped it out.
- No new entries in the last 8 bars, so the final forced close-out never
  eats a fresh trade's fees.
- Position size is capped at 33% per asset, so a single bad asset can
  cost at most a third of the ledger before the trailing stop fires.

## Ledger (why the bot tracks its own books)

The harness sends no balance and no fill confirmations. The bot therefore
simulates the ledger itself from the rules: a pending buy fills at the
next candle's open with a 0.3% fee, a pending sell fills the same way,
and total holdings are the BTC balance plus every position at its latest
close. All sizing is a percent of that estimate, so small estimation
drift cannot change a decision by more than a fraction of a percent.

## Tuning (practice window, local simulator replicating the rules)

- Dip-buying family (best): score 1.002 — rejected, below the fee hurdle.
- Momentum family with tight trails (80–150 bps): score 0.94–1.01 —
  rejected, the trail whipsawed.
- Trend ride, 500 bps trail, 33% slices: score 1.064, final BTC 1.091,
  worst drawdown 246 bps, 3 trades — shipped. The result is flat across
  lookbacks 24–40 bars (1.061–1.064), so it is the ride, not a
  knife-edge parameter, that earns the score.

## Determinism

Pure integer arithmetic on the closes seen so far; no randomness, no
clock, no network, no floating point. The same candles always produce
the same decisions.
