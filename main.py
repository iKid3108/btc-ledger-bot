#!/usr/bin/env python3
"""BTC Ledger bot: dip-buy mean reversion on ETH/SOL/RAY quoted in BTC.

Reads one JSON line per 15-minute candle on stdin, writes exactly one JSON
decision line per line on stdout, exits at EOF. Pure integer arithmetic,
no randomness, no network, no state beyond the candles it has seen.
"""
import sys
import json

# --- Tunable parameters (defaults are the shipped configuration) ---
LB = 32            # lookback bars for the entry average (32 x 15 min = 8 h)
LB_S = 16          # short average for the trend filter
LB_L = 48          # long average for the trend filter
DIP_BPS = 20       # momentum entry: close this far above the LB average
TP_BPS = 10000     # take profit is effectively disabled (2x entry); the
                   # trailing stop is the exit
TRAIL_BPS = 500    # sell when close falls this far below the peak since entry
PCT_BUY = 33       # buy this percent of total holdings per entry
MAXHOLD = 288      # force exit after this many bars (effectively never: the
                   # window is 288 bars)
COOLDOWN = 4       # bars after a sell before the same asset may be re-bought
NO_BUY_LAST = 8    # do not open new positions in the last N bars of the window
TREND = True       # require the short average above the long average to buy
FALLBACK_BAR = 200 # if no trade has filled by this bar, relax the entry to a
                   # dip + uptick (no trend filter) so the entry still clears
                   # the one-trade bar in any regime
MODE = "mom"       # "dip": buy a dip below the LB average; "mom": buy a close
                   # above the LB average (breakout / trend ride)
WINDOW_BARS = 288  # steps in the window (practice and final alike)

START_PBTC = 10 ** 12
FEE_NUM = 9970     # 0.3% fee: fills keep 9970/10000 of value
FEE_DEN = 10000
ASSETS = ("ETH", "SOL", "RAY")


class AssetState:
    __slots__ = ("closes", "qty", "pending", "pend_spend", "pend_qty",
                 "entry", "peak", "held", "cool")

    def __init__(self):
        self.closes = []     # closes seen so far, oldest first
        self.qty = 0         # units held, in 10^-12 units
        self.pending = None  # 'buy' | 'sell' | None: order decided, not yet filled
        self.pend_spend = 0  # pBTC reserved for a pending buy
        self.pend_qty = 0    # units to sell on a pending sell
        self.entry = 0       # fill price (open) of the current position
        self.peak = 0        # highest close since entry
        self.held = 0        # bars held in the current position
        self.cool = 0        # bars left of re-buy cooldown after a sell


def main():
    btc = START_PBTC       # BTC balance estimate (pBTC)
    reserved = 0           # pBTC reserved by buys waiting to fill
    trades_done = 0        # filled orders so far (drives the fallback entry)
    states = {a: AssetState() for a in ASSETS}
    step = -1              # 0-based step index, from distinct timestamps
    last_t = None
    out = sys.stdout

    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
            asset = msg["asset"]
            o = int(msg["open"])
            c = int(msg["close"])
            t = int(msg["t"])
        except Exception:
            out.write('{"action":"hold"}\n')
            out.flush()
            continue
        if asset not in states:
            out.write('{"action":"hold"}\n')
            out.flush()
            continue
        if t != last_t:
            step += 1
            last_t = t
        st = states[asset]

        # A pending order for this asset fills at this candle's open.
        if st.pending == "buy":
            qty = (st.pend_spend * FEE_NUM // FEE_DEN) * 10 ** 12 // o
            if qty > 0:
                st.qty += qty
                btc -= st.pend_spend
                st.entry = o
                st.peak = o
                st.held = 0
                trades_done += 1
            reserved -= st.pend_spend
            st.pending = None
            st.pend_spend = 0
        elif st.pending == "sell":
            proceeds = (st.pend_qty * o // 10 ** 12) * FEE_NUM // FEE_DEN
            st.qty -= st.pend_qty
            btc += proceeds
            st.cool = COOLDOWN
            trades_done += 1
            st.pending = None
            st.pend_qty = 0

        st.closes.append(c)
        if len(st.closes) > LB_L:
            st.closes.pop(0)
        if st.qty > 0:
            if c > st.peak:
                st.peak = c
            st.held += 1
        if st.cool > 0:
            st.cool -= 1

        # Total holdings estimate: BTC balance + positions at latest closes.
        total = btc
        for s in states.values():
            if s.qty and s.closes:
                total += s.qty * s.closes[-1] // 10 ** 12

        action = "hold"
        if st.pending is None:
            if st.qty > 0:
                # Exit: take profit, trailing stop, or max hold time.
                if (c * 10000 >= st.entry * (10000 + TP_BPS)
                        or c * 10000 <= st.peak * (10000 - TRAIL_BPS)
                        or st.held >= MAXHOLD):
                    action = "sell"
                    st.pending = "sell"
                    st.pend_qty = st.qty
            elif (st.cool == 0 and step >= 0
                    and (WINDOW_BARS - 1 - step) > NO_BUY_LAST
                    and len(st.closes) >= LB):
                avg = sum(st.closes[-LB:]) // LB
                if MODE == "dip":
                    signal = c * 10000 < avg * (10000 - DIP_BPS)
                else:  # "mom": breakout above the average
                    signal = c * 10000 > avg * (10000 + DIP_BPS)
                uptick = c > st.closes[-2]
                trend = True
                if TREND and len(st.closes) >= LB_L:
                    ma_s = sum(st.closes[-LB_S:]) // LB_S
                    ma_l = sum(st.closes[-LB_L:]) // LB_L
                    trend = ma_s > ma_l
                # Fallback: if nothing has traded by FALLBACK_BAR, take the
                # first dip + uptick on any asset, trend filter aside, so the
                # entry still clears the one-trade bar in any regime.
                fallback = (trades_done == 0 and step >= FALLBACK_BAR
                            and c * 10000 < avg * (10000 - DIP_BPS))
                if (signal and uptick and trend) or (fallback and uptick):
                    spend = total * PCT_BUY // 100
                    if spend > 0 and spend <= btc - reserved:
                        action = "buy"
                        st.pending = "buy"
                        st.pend_spend = spend
                        reserved += spend

        if action == "buy":
            out.write('{"action":"buy","pct":%d}\n' % PCT_BUY)
        elif action == "sell":
            out.write('{"action":"sell","pct":100}\n')
        else:
            out.write('{"action":"hold"}\n')
        out.flush()


if __name__ == "__main__":
    main()
