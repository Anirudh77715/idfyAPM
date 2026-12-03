"""Trace reweighting and a single-worker simulation of Part 1's central lease ledger.

CPU seconds mean serial, wall-clock, whole-instance occupancy. No vCPU divisor.
The local worker is untimed. A *simulated production* lease that expires charges
its full allotment and refers the object. Raw local seconds are never censored.
"""
from collections import deque
import math

import numpy as np
import pandas as pd


MIX = {"pdf": .45, "jpg": .18, "tiff": .10, "docx": .08, "png": .06,
       "eml": .05, "xlsx": .04, "txt": .02, "pptx": .015, "csv": .005}
# Columns are duplicate share, PDF raster share, effective CPU time multiplier,
# discretionary visit-demand multiplier. These are sensitivity inputs.
SCENARIOS = {
    # CPU multipliers for scan_heavy / slow / worst are replaced at run time by measured values
    # (300/200 dpi OCR time ratio; loss of the measured multi-worker credit).
    "baseline": (.20, .24, 1., 1.), "under": (.35, .14, .8, 1.),
    "scan_heavy": (.10, .38, 1.25, 1.),
    "low_duplicate": (.05, .24, 1., 1.),
    "slow": (.20, .24, 3., 1.),
    "high_escalation": (.20, .24, 1., 1.6),
    "worst_unpaced": (.05, .38, 1.25, 1.6), "paced_worst": (.05, .38, 1.25, 1.6),
    # Combined stress: scan-heavy traffic (Part 1 spike mix at 300 dpi) on instances that also lose
    # their multi-worker credit. CPU multiplier replaced at run time by measured 300/200 dpi x credit.
    "scan_heavy_slow": (.10, .38, 1.25*3., 1.),
}
RESCUE = 3000.   # unspent capacity withheld for critical work, not a cash expense
UNIT = dict(native=1., decision=1., fast=1., deep=1.)


def scenario_params(name, cfg=None):
    """Resolve a scenario; run_experiment overrides entries with measured multipliers."""
    over = (cfg or {}).get("scenario_overrides", {})
    return tuple(over.get(name, SCENARIOS[name]))
STAGES = ("fast", "deep", "mock")


def apportion(n, weights):
    """Integer largest remainder with deterministic tie-breaking."""
    a = np.asarray(weights, dtype=float)
    if n < 0 or not len(a) or a.sum() <= 0:
        raise ValueError("invalid population or allocation weights")
    a = a / a.sum() * int(n)
    rounded = np.floor(a).astype(int)
    rounded[np.argsort(-(a-rounded), kind="stable")[:int(n)-rounded.sum()]] += 1
    return rounded


def _raster(value):
    s = str(value).strip().lower()
    return any(t in s for t in ("scan", "image", "mixed", "raster")) and s not in {
        "not_scanned", "no_scan", "unscanned"}


def _frame(df, observed=False):
    """Format strata. observed=True bins PDFs by what parsing revealed (native_raster_pages), which a
    run knows only for objects it has already opened; otherwise by the benchmark's scan label."""
    d = pd.DataFrame(df).copy().reset_index(drop=True)
    d["_format"] = d["format"].astype(str).str.lower().replace({"jpeg":"jpg","tif":"tiff",
                                                               "msg":"eml","other":"csv"})
    if observed and "native_raster_pages" in d:
        raster = pd.to_numeric(d["native_raster_pages"], errors="coerce").fillna(0) > 0
    else:
        raster = d["scan_status"].map(_raster)
    d["_bin"] = np.where((d["_format"] == "pdf") & raster, "pdf_raster", d["_format"])
    return d


def _blocks(d, sc, n):
    """Each production stratum chooses measured rows. Missing cells are explicit."""
    dup, raster, _, _ = sc
    formats = list(MIX)
    nf = apportion(n, list(MIX.values()))
    uf = apportion(round(n*(1-dup)), list(MIX.values()))
    for fmt, original, unique in zip(formats, nf, uf):
        keys = [fmt, "pdf_raster"] if fmt=="pdf" else [fmt]
        frac = [1-raster,raster] if fmt=="pdf" else [1.]
        for key, count, reps in zip(keys, apportion(original,frac), apportion(unique,frac)):
            ix = np.flatnonzero(d["_bin"].to_numpy()==key)
            donor = key
            if not len(ix):
                ix = np.flatnonzero(d["_format"].to_numpy()==fmt)
                donor = fmt+" pooled"
            if not len(ix):
                ix, donor = np.arange(len(d)), "all formats pooled"
            yield fmt, key, donor, ix, int(count), int(reps)


def _weights(d, ix, count, reps):
    rows = d.iloc[ix]
    # Reusable work is charged just once in each digest group in the measured
    # trace. Scale the *sum* of those operations by reps / observed digest count.
    return count / len(ix), reps / max(1,rows["checksum"].nunique())


def _number(row, field):
    value = row.get(field, 0)
    return float(value) if pd.notna(value) else 0.


def _units(row, wo, wu, sc, prod=UNIT):
    """Production occupancy for one measured row's slice: prototype seconds x size scaling / instance credit."""
    _, _, slowdown, demand = sc
    return dict(
        reads=wu*_number(row,"s3_reads"),
        basic_sec=slowdown*(wu*_number(row,"native_seconds")*prod["native"]
                            +wo*_number(row,"decision_seconds")*prod["decision"]),
        fast_sec=slowdown*demand*wu*_number(row,"fast_seconds")*prod["fast"],
        deep_sec=slowdown*demand*wu*_number(row,"deep_seconds")*prod["deep"],
        in_tokens=demand*wo*_number(row,"mock_input_tokens"),
        out_tokens=demand*wo*_number(row,"mock_output_tokens"),
    )


def _charges(u,r):
    return {"basic":u["basic_sec"]*r["cpu"]/3600+u["reads"]*r["get_k"]/1000,
            "fast":u["fast_sec"]*r["cpu"]/3600,"deep":u["deep_sec"]*r["cpu"]/3600,
            "mock":(u["in_tokens"]*r["input_m"]+u["out_tokens"]*r["output_m"])/1e6}


def _fixed(r):
    return 64*r["cpu"]+12*r["t4"]+10*r["input_m"]+.25*r["output_m"]+2000.


def _limits(pilot, cols, floor):
    vals = pilot.reindex(columns=cols, fill_value=0).sum(axis=1)
    vals = vals[vals>0]
    return max(floor, float(vals.quantile(.99))*2 if len(vals) else 0.)


FIXED_ITEMS = (  # Imported from Part 1's ledger; not measured by the prototype.
    ("CPU orchestration", "cpu_hours", 64.),
    ("T4 pilot + shadow", "t4_hours", 12.),
    ("Pilot / audit LLM input", "input_tokens", 10_000_000.),
    ("Pilot / audit LLM output", "output_tokens", 250_000.),
    ("Incremental label QA", "inr", 2000.),
)

# (projection label, measured ledger used, scenario parameters, paced?)
PROJECTIONS = (
    ("baseline", "baseline", "baseline", True),
    ("under_budget", "under", "under", True),
    ("scan_heavy_unpaced", "unpaced", "scan_heavy", False),
    ("scan_heavy_paced", "scan_heavy", "scan_heavy", True),
    ("low_duplicate", "unpaced", "low_duplicate", False),
    ("slower_throughput_unpaced", "unpaced", "slow", False),
    ("slower_throughput_paced", "slow", "slow", True),
    ("higher_escalation", "unpaced", "high_escalation", False),
    ("worst_unpaced", "unpaced", "worst_unpaced", False),
    ("worst_paced", "paced_worst", "paced_worst", True),
    ("scan_heavy_slow_unpaced", "unpaced", "scan_heavy_slow", False),
    ("scan_heavy_slow_paced", "scan_heavy_slow", "scan_heavy_slow", True),
    # Fixed verification modes, no controller: the cap is only checked by this projection.
    ("lean_mode_unpaced", "lean", "baseline", False),
    ("extra_mode_unpaced", "extra", "baseline", False),
)


def row_weights(ledger, cfg, scenario):
    """Originals each measured row stands for in one scenario's 5M projection (integers summing to
    cfg['objects']). project() counts routes and referrals with exactly these weights, and the
    eligibility table uses them for its mix-weighted quality estimate."""
    d = _frame(ledger)
    w = np.zeros(len(d), dtype=np.int64)
    for _fmt, _key, _donor, ix, count, _reps in _blocks(d, scenario_params(scenario, cfg), int(cfg["objects"])):
        w[ix] += apportion(count, np.ones(len(ix)))
    return w


def project(ledgers, cfg):
    """Reweight measured per-object ledgers to the assignment's 5M format mix.

    Paced scenarios use the lease-capped units the controller actually settled.
    Unpaced scenarios reweight the uncontrolled normal-mode ledger. Route counts
    are integer-apportioned inside each format stratum and sum to cfg['objects'].
    """
    r, n = cfg["rates"], int(cfg["objects"])
    prod = cfg.get("production_scaling", UNIT)
    rows, detail = [], []
    for label, source, scenario, paced in PROJECTIONS:
        if source not in ledgers:
            continue   # the caller checks that every scenario it needs was measured
        d = _frame(ledgers[source])
        sc = scenario_params(scenario, cfg)
        dup = sc[0]
        totals = dict(reads=0., basic_sec=0., fast_sec=0., deep_sec=0., in_tokens=0., out_tokens=0.)
        routes = {}
        for fmt, key, donor, ix, count, reps in _blocks(d, sc, n):
            wo, wu = _weights(d, ix, count, reps)
            block = dict.fromkeys(totals, 0.)
            for i in ix:
                row = d.iloc[i].to_dict()
                if paced and row.get("lease_scenario") == scenario:
                    u = {k: _number(row, "lease_"+k) for k in block}
                else:
                    u = _units(row, wo, wu, sc, prod)
                for k in block:
                    block[k] += u[k]
            charges = _charges(block, r)
            detail.append(dict(scenario=label, format=fmt, stratum=key, donor=donor, measured_rows=len(ix),
                               originals=count, unique=reps, **block, **{k+"_inr": v for k, v in charges.items()}))
            for k in totals:
                totals[k] += block[k]
        # Route and referral counts use the same integer row weights as the quality estimate.
        weights = row_weights(ledgers[source], cfg, scenario)
        for route, k in zip(d["route"], weights):
            routes[route] = routes.get(route, 0) + int(k)
        charges = _charges(totals, r)
        fixed = _fixed(r)
        total = sum(charges.values()) + fixed
        assert sum(routes.values()) == n, (label, sum(routes.values()))
        rows.append(dict(
            scenario=label, ledger=source, paced=paced, originals=n,
            unique_documents=int(round(n*(1-dup))), duplicate_share=dup,
            pdf_raster_share=sc[1], cpu_time_multiplier=sc[2], escalation_multiplier=sc[3],
            s3_reads=totals["reads"],
            cpu_instance_hours=(totals["basic_sec"]+totals["fast_sec"]+totals["deep_sec"])/3600 + 64,
            t4_instance_hours=12., a100_instance_hours=0.,
            llm_input_tokens=totals["in_tokens"] + 10_000_000, llm_output_tokens=totals["out_tokens"] + 250_000,
            reviews=routes.get("review", 0),
            **{"route_"+k: v for k, v in sorted(routes.items())},
            basic_inr=charges["basic"], fast_ocr_inr=charges["fast"], deep_ocr_inr=charges["deep"],
            llm_inr=charges["mock"], fixed_inr=fixed, total_rupees=total,
            headroom_vs_100000=100000-total, under_hard_cap_99000=total <= cfg["cap"],
            cost_per_original=total/n))
    projection = pd.DataFrame(rows).fillna(0)
    route_cols = [c for c in projection if c.startswith("route_")]
    projection[route_cols] = projection[route_cols].astype(int)
    assert (projection[route_cols].sum(axis=1) == n).all()
    return projection, pd.DataFrame(detail)


class Controller:
    """One sequential reservation owner, with no concurrent writers or retries.

    Each call represents the slice of a 5M inventory indicated by that object's
    test stratum. The hard limit applies to these authorized production charges.
    A per-item CPU lease expires and sends the item to review on exhaustion.

    strata="observable" (default): before an object is parsed the controller knows only what the
    free inventory lists (format, size, checksum). Unopened PDFs are forecast with a raster share
    estimated from the pilot's own parse, updated at every checkpoint from the PDFs parsed so far.
    strata="oracle" reproduces the submitted run, which read every PDF's scan label before parsing;
    it is kept only to measure what that knowledge was worth. In both, the simulated bucket's true
    strata settle spend: they stand for what processing an object actually costs.
    """
    PRIOR_STRENGTH = 10.   # the pilot's raster share counts as this many parsed PDFs

    def __init__(self, pilot, manifest, scenario, config, strata="observable"):
        if strata not in ("observable", "oracle"): raise ValueError(strata)
        self.scenario, self.cfg, self.r, self.strata = scenario, config, config["rates"], strata
        if scenario not in SCENARIOS: raise ValueError(scenario)
        self.sc = scenario_params(scenario, config)
        self.prod = config.get("production_scaling", UNIT)
        self.mode_multipliers = {k: np.asarray(v, float) for k, v in config.get("mode_multipliers", {
            "extra": [1., 1.12, 1.40, 1.30], "normal": [1., 1., 1., 1.], "lean": [1., .78, .65, .60]}).items()}
        m, p = _frame(manifest), _frame(pilot, observed=True)
        for col, k in (("native_seconds", "native"), ("decision_seconds", "decision"),
                       ("fast_seconds", "fast"), ("deep_seconds", "deep")):
            p[col] = p[col]*self.prod[k]   # pilot priced at production size and instance credit
        n, self.cap = config["objects"], config["cap"]
        self.l = len(m)
        self.is_pdf = (m["_format"] == "pdf").to_numpy()
        self.true_bin = m["_bin"].to_numpy()
        # Known stratum per row: formats come from the free inventory; a PDF's is learnt when parsed.
        self.observed_bin = np.where(self.is_pdf, "", m["_format"].to_numpy()).astype(object)
        seen, first = set(), []
        for key in m.checksum:
            first.append(key not in seen)
            seen.add(key)
        self.first = np.array(first, bool)
        self.wo, self.wu = np.zeros(self.l), np.zeros(self.l)
        self.e_true = np.zeros((self.l, 4))   # pilot-priced expected charges per row, true strata
        self.unit, totals = {}, {}
        self.stage_limit = {s:_limits(p,[s+"_seconds"],.25) for s in ["fast","deep"]}
        native_max = _limits(p,["native_seconds"],.04)
        decision_max = _limits(p,["decision_seconds"],.03)
        for fmt,key,donor,ix,count,reps in _blocks(m,self.sc,n):
            wo,wu = _weights(m,ix,count,reps)
            self.wo[ix] += wo
            self.wu[ix] += wu
            pp = p[p["_bin"]==key]
            if pp.empty: pp = p[p["_format"]==fmt]
            if pp.empty: pp = p
            pooled = pp.select_dtypes(include="number").sum().to_dict()
            # Pilot cost per production original (decisions, tokens) and per unique content (GET, parse, OCR).
            per_o = np.asarray(list(_charges(_units(pooled,1/len(pp),0.,self.sc),self.r).values()))
            per_u = np.asarray(list(_charges(_units(pooled,0.,1/max(1,pp.checksum.nunique()),self.sc),self.r).values()))
            self.unit[key] = (per_o, per_u)
            totals[key] = (count, reps)
            self.e_true[ix] += wo*per_o + np.outer(self.first[ix]*wu, per_u)
        # What the free inventory supports for an unopened PDF: the PDF share of the bucket spread
        # evenly over test PDFs, and a raster share estimated from the pilot's own parse.
        n_pdf = sum(totals.get(k, (0, 0))[0] for k in ("pdf", "pdf_raster"))
        u_pdf = sum(totals.get(k, (0, 0))[1] for k in ("pdf", "pdf_raster"))
        self.wo_prior = n_pdf/max(1, self.is_pdf.sum())
        self.wu_prior = u_pdf/max(1, (self.first & self.is_pdf).sum())
        pilot_pdf = p[p["_format"]=="pdf"]
        self.raster_prior = float((pilot_pdf["_bin"]=="pdf_raster").mean()) if len(pilot_pdf) else 0.
        self.raster_hat = self.raster_prior
        self.obs_n, self.obs_w, self.obs_raster_w = 0, 0., 0.
        _,_,speed,_ = self.sc
        self.basic_unit = (self.r["get_k"]/1000+native_max*speed*self.r["cpu"]/3600,
                           decision_max*speed*self.r["cpu"]/3600)
        wo_b, wu_b = self.wo.copy(), self.wu.copy()
        if strata == "observable":
            wo_b[self.is_pdf], wu_b[self.is_pdf] = self.wo_prior, self.wu_prior
        self.base_budget = self.first*wu_b*self.basic_unit[0] + wo_b*self.basic_unit[1]
        self.fixed = _fixed(self.r)
        self.rescue = config.get("rescue_reserve",RESCUE)
        # Cap the *guaranteed future* basic leases to half the spendable budget;
        # unused time is released on settlement. Saturated basic leases time out.
        spendable = self.cap-self.fixed-self.rescue
        self.base_scale = min(1., spendable*.5/max(1e-12,self.base_budget.sum()))
        self.base_budget *= self.base_scale
        self.future_basic = float(self.base_budget.sum())
        self.settled = self.committed = self.critical_spend = 0.
        self.idx = -1
        # The first OCR visit to an unreadable page is basic handling (Part 1 keeps fast OCR funded
        # in the paced spike). Reserve its expected production cost plus 25% for every remaining object.
        self.fast_reserve = np.zeros(self.l)
        self.basic_ocr_underfunded = False
        self._reserve_fast(0)
        self.future_fast = float(self.fast_reserve.sum())
        self.stop = False
        self.forecast_prior = self._remaining(0).copy()
        self.mode, self.low = "normal",0
        self.horizon, self.next_checkpoint = n/100,0.
        self.done = 0.
        self.recent = deque(maxlen=4)
        self.period_actual, self.period_expected = np.zeros(4),np.zeros(4)
        self.caps = dict(fast=0.,deep=0.,mock=0.)
        self.checkpoints=[]

    def _pdf_units(self, share):
        po, pu = self.unit["pdf"], self.unit.get("pdf_raster", self.unit["pdf"])
        return (1-share)*po[0]+share*pu[0], (1-share)*po[1]+share*pu[1]

    def _expected(self, start, oracle=False):
        """Pilot-priced charges per row from `start`. Rows with a known stratum use it; unopened PDFs
        (observable mode) use the inventory prior and the current raster-share estimate."""
        e = self.e_true[start:].copy()
        if self.strata == "observable" and not oracle and "pdf" in self.unit:
            k = self.is_pdf[start:] & (self.observed_bin[start:] == "")
            if k.any():
                po, pu = self._pdf_units(self.raster_hat)
                e[k] = self.wo_prior*po + np.outer(self.first[start:][k]*self.wu_prior, pu)
        return e

    def _remaining(self, start, oracle=False):
        return self._expected(start, oracle).sum(axis=0)

    def _reserve_fast(self, start):
        reserve = self._expected(start)[:,1]*1.25
        room = max(0., (self.cap-self.fixed-self.rescue)*.95-self.settled-self.future_basic)
        self.basic_ocr_underfunded = bool(reserve.sum() > room)
        if self.basic_ocr_underfunded:
            reserve *= room/max(1e-12, reserve.sum())
        self.fast_reserve[start:] = reserve

    def _checkpoint(self):
        if np.any(self.period_expected):
            self.recent.append((self.period_actual.copy(),self.period_expected.copy()))
        self.period_actual[:] = 0
        self.period_expected[:] = 0
        if self.strata == "observable" and self.obs_n:
            share = self.obs_raster_w/max(1e-12, self.obs_w)
            k0 = self.PRIOR_STRENGTH
            self.raster_hat = (self.obs_n*share + k0*self.raster_prior)/(self.obs_n + k0)
            self._reserve_fast(self.idx)
        act = sum((x for x,_ in self.recent),np.zeros(4))
        exp = sum((x for _,x in self.recent),np.zeros(4))
        # Four-batch rolling observed / pilot correction, shrunk by one pilot batch.
        prior = self.forecast_prior/100+1.
        adj = (act+prior)/(exp+prior)
        remaining_rescue = max(0.,self.rescue-self.critical_spend)
        modes = self.mode_multipliers
        def forecast(values):
            return {m:self.settled+self.committed+self.fixed+remaining_rescue+float(sum(values*k))
                    for m,k in modes.items()}
        values = np.maximum(0,self._remaining(self.idx))*adj
        forecasts = forecast(values)
        oracle = forecast(np.maximum(0,self._remaining(self.idx, oracle=True))*adj)
        # Part 1: if no validated mode fits the operating ceiling, stop discretionary admissions,
        # keep basic handling and critical rescue, and flag the quality risk.
        self.stop = min(forecasts.values()) > self.cap
        current = forecasts[self.mode]
        self.low = self.low+1 if current<75000 else 0
        if current > 80000:
            qualifies = [m for m in modes if forecasts[m]<=80000]
            self.mode = qualifies[0] if qualifies else "lean"
        elif self.low>=2:
            next_mode = {"lean":"normal","normal":"extra","extra":"extra"}[self.mode]
            if forecasts[next_mode]<=80000: self.mode=next_mode
            self.low=0
        chosen = values*modes[self.mode]
        self.checkpoints.append(dict(scenario=self.scenario, strata=self.strata, original_index=self.idx,
            represented_objects=round(self.done), settled=self.settled,committed=self.committed,
            remaining_basic=float(chosen[0]),remaining_escalation=float(sum(chosen[1:])),
            fixed_remaining=self.fixed,critical_reserve=remaining_rescue,
            forecast=forecasts[self.mode],mode=self.mode,normal_forecast=forecasts["normal"],
            lean_forecast=forecasts["lean"],extra_forecast=forecasts["extra"],
            oracle_strata_forecast=oracle[self.mode],
            raster_share_estimate=self.raster_hat if self.strata=="observable" else None,
            raster_share_scenario=self.sc[1], pdfs_parsed=self.obs_n,
            discretionary_stop=self.stop,basic_ocr_underfunded=self.basic_ocr_underfunded,
            future_basic_reserved=self.future_basic,future_ocr_reserved=float(self.fast_reserve[self.idx:].sum())))

    def begin(self,index,row):
        if index != self.idx+1 or self.committed>1e-6: raise RuntimeError("unsettled or unordered work")
        self.idx=index
        self.future_basic=float(self.base_budget[index:].sum())
        # Discrete prototype objects may cross several 50k thresholds atomically.
        while self.done+1e-7 >= self.next_checkpoint and self.next_checkpoint<self.cfg["objects"]:
            self._checkpoint()
            self.next_checkpoint+=self.horizon
        self.future_basic=float(self.base_budget[index+1:].sum())
        self.future_fast=float(self.fast_reserve[index+1:].sum())
        self.grants=dict(basic=self.base_budget[index],fast=0.,deep=0.,mock=0.)
        self.committed=float(self.base_budget[index])
        self.base_admitted=True
        self.critical_grants=set()
        self.max_authorized=self.settled+self.committed+self.fixed+self.future_basic+self.future_fast
        self._row_admissions=set()
        self._guard()

    def observe(self, record):
        """Called once the current object is parsed. For a PDF, parsing reveals whether pages are raster:
        that feeds the raster-share estimate (used from the next checkpoint) and sizes its basic lease."""
        i = self.idx
        if not self.is_pdf[i] or self.observed_bin[i]:
            return
        raster = bool(record.get("raster_pages", 0)) and not record.get("error")
        self.observed_bin[i] = "pdf_raster" if raster else "pdf"
        self.obs_n += 1
        self.obs_w += self.wo[i]
        self.obs_raster_w += self.wo[i]*raster
        if self.strata == "observable":
            need = (self.first[i]*self.wu[i]*self.basic_unit[0] + self.wo[i]*self.basic_unit[1])*self.base_scale
            extra = need-self.grants["basic"]
            reserve = max(0, self.rescue-self.critical_spend)
            available = self.cap-self.fixed-self.settled-self.committed-self.future_basic-self.future_fast-reserve
            if extra > 1e-12 and extra <= available:
                self.grants["basic"] += extra
                self.committed += extra
                self._guard()

    def _guard(self):
        pledged=self.settled+self.committed+self.fixed+max(0,self.future_basic)+max(0,self.future_fast)
        if pledged>self.cap+1e-5: raise AssertionError("production authorization ceiling exceeded")
        self.max_authorized=max(self.max_authorized,pledged)

    def admit(self,stage,critical=False,basic=False):
        """basic=True only for the first OCR visit to pages with no usable native text."""
        if stage not in STAGES: raise ValueError(stage)
        if basic and stage!="fast": raise ValueError("only the first fast OCR visit is basic handling")
        i=self.idx
        wo,wu=self.wo[i],self.wu[i]
        _,_,slower,demand=self.sc
        weight=(wo if stage=="mock" else wu)*demand
        if self.stop and not (critical or basic):
            return False
        if self.mode=="lean" and not basic and stage not in self._row_admissions:
            quota={"deep":350000.,"mock":600000.,"fast":2_000_000.}[stage]
            # Ring-fence 15% of each admission pool for critical rescues.
            if self.caps[stage]+weight>quota*(1. if critical else .85):
                return False
        reserve=0. if critical else max(0,self.rescue-self.critical_spend)
        available=max(0.,self.cap-self.fixed-self.settled-self.committed-self.future_basic-self.future_fast-reserve)
        if stage=="mock":
            ti,to=(1000,24) if self.mode=="lean" else (1200,32)
            maximum=wo*demand*(ti*self.r["input_m"]+to*self.r["output_m"])/1e6
            if maximum>available: return False
        else:
            maximum=wu*demand*slower*self.stage_limit[stage]*self.r["cpu"]/3600
            if maximum>available: return False
        self.grants[stage]+=maximum
        self.committed+=maximum
        if stage not in self._row_admissions: self.caps[stage]+=weight
        self._row_admissions.add(stage)
        if critical:self.critical_grants.add(stage)
        self._guard()
        return True

    def finish(self,ledger_row):
        i=self.idx
        units=_units(ledger_row,self.wo[i],self.wu[i],self.sc,self.prod)
        raw=_charges(units,self.r)
        timeout=[]
        for s,c in raw.items():
            if c<=self.grants[s]+1e-8: continue
            timeout.append(s)
            if s=="basic":
                get_cost=units["reads"]*self.r["get_k"]/1000
                if get_cost>self.grants[s]: raise RuntimeError("unfunded mandatory GET")
                units["basic_sec"]=(self.grants[s]-get_cost)*3600/self.r["cpu"]
            elif s=="mock":
                raise ValueError("mock response exceeded reserved token limit")
            else:
                units[s+"_sec"]=self.grants[s]*3600/self.r["cpu"]
        charges=_charges(units,self.r)
        self.critical_spend+=sum(charges[s] for s in self.critical_grants)
        # Pilot-priced expectation for this row, now that its stratum is known.
        b = self.observed_bin[i] or self.true_bin[i]
        if self.strata == "observable" and self.is_pdf[i] and b in self.unit:
            po, pu = self.unit[b]
            expected = self.wo[i]*po + self.first[i]*self.wu[i]*pu
        else:
            expected = self.e_true[i]
        self.period_expected+=expected
        self.period_actual+=np.array(list(charges.values()))
        self.settled+=sum(charges.values())
        self.committed=0.
        self.done+=self.wo[i]
        self._guard()
        ledger_row.update({"lease_"+k:v for k,v in units.items()})
        ledger_row.update(lease_timeout=",".join(timeout),lease_scenario=self.scenario,lease_strata=self.strata,
            lease_max_authorized=self.max_authorized,lease_variable_settled=self.settled,
            lease_scenario_weight=self.wo[i],lease_total_with_fixed=self.settled+self.fixed)
        if timeout:
            ledger_row.update(route="review",predicted_class="REVIEW",review_reason="production_lease_timeout")
        return "production_lease_timeout" if timeout else ""
