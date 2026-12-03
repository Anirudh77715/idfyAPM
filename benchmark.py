"""Measured production-size throughput. Runs before the policy is frozen; reads no test object.

The prototype's synthetic pages are small (about 770 x 920 px) and sparse, so their OCR time
understates real bank scans. This module measures, on this machine:

* single-thread Tesseract seconds per dense A4 page at 200 dpi (fast route) and 300 dpi + contrast (deep route);
* native text extraction seconds for a dense 8-page, born-digital A4 PDF;
* local-classifier scoring seconds for that PDF's text versus prototype documents;
* multi-process speedup with 1, 4 and 8 concurrent OCR workers.

An 8-vCPU cloud instance is assumed to expose 4 physical cores (SMT pairs). The instance credit is
therefore the measured 4-worker speedup, with no credit for hyper-threading. Production seconds are
prototype seconds x (production-size time / prototype-size time) / instance credit.
"""
from __future__ import annotations

import io
import os
import random
import statistics
import tempfile
import time
from multiprocessing import get_context
from pathlib import Path

os.environ.setdefault("OMP_THREAD_LIMIT", "1")

import fitz
from PIL import Image, ImageDraw, ImageFont, ImageOps

import extract
from corpus import SCHEMAS

A4 = (8.27, 11.69)


def _lines(rng, n):
    vocab = " ".join(" ".join(s).replace("|", " ") for s in SCHEMAS).split()
    return [" ".join(rng.choice(vocab) for _ in range(12)) + f" {rng.randrange(10**5, 10**6)}" for _ in range(n)]


def dense_page(dpi, seed, lines=48):
    rng = random.Random(seed)
    w, h = int(A4[0]*dpi), int(A4[1]*dpi)
    img = Image.new("L", (w, h), 255)
    draw = ImageDraw.Draw(img)
    size = int(10.5/72*dpi)
    font = ImageFont.load_default(size=size)
    y = int(.75*dpi)
    for line in _lines(rng, lines):
        draw.text((int(.75*dpi), y), line, font=font, fill=25)
        y += int(size*1.45)
    return img


def _ocr_file(path):
    with Image.open(path) as img:
        return len(extract._recognize(img.convert("L"))[0])  # English, as in the frozen run


def _timed_single(images, deep=False):
    extract._recognize(images[0])  # warm the engine
    times = []
    for img in images:
        start = time.perf_counter()
        if deep:
            img = ImageOps.autocontrast(img)
        extract._recognize(img)
        times.append(time.perf_counter() - start)
    return statistics.median(times)


class BenchmarkError(RuntimeError):
    """The fresh hardware benchmark could not produce a timing. Raised with the next steps to take."""


def _parallel(paths, workers, timeout):
    """Pages per second with `workers` spawned OCR processes. Each pool phase is bounded by `timeout`
    seconds; a stalled or crashed pool is terminated and reported instead of hanging the run."""
    ctx = get_context("spawn")
    pool = ctx.Pool(workers)
    try:
        try:
            pool.map_async(_ocr_file, paths[:workers]).get(timeout)  # start-up and engine load excluded
            start = time.perf_counter()
            pool.map_async(_ocr_file, paths, chunksize=1).get(timeout)
            return len(paths) / (time.perf_counter() - start)
        except Exception as exc:  # TimeoutError, a worker crash, or a failed spawn
            raise BenchmarkError(
                f"Parallel OCR benchmark with {workers} worker(s) did not finish within {timeout:.0f} s "
                f"({type(exc).__name__}: {exc}). Likely causes: low free memory (each worker loads its own "
                f"Tesseract engine), security software scanning spawned processes, or a busy machine. "
                f"Next steps: close other heavy processes and re-run; or use fewer workers "
                f"(run_experiment.py --bench-workers 1,4) or a longer bound (--bench-timeout 1800); "
                f"or replay a saved benchmark with --reuse-benchmark <run>/throughput_benchmark.json, "
                f"in which case every projection is labelled as using that saved throughput.") from exc
    finally:
        pool.terminate()
        pool.join()


def _native_pdf(dpi_seed):
    rng = random.Random(dpi_seed)
    doc = fitz.open()
    for _ in range(8):
        page = doc.new_page(width=595, height=842)
        page.insert_textbox(fitz.Rect(40, 40, 555, 800), "\n".join(_lines(rng, 52)), fontsize=9)
    data = doc.tobytes(garbage=2, deflate=True)
    doc.close()
    return data


def measure(prototype_store, model=None, prototype_docs=(), seed=7, pages=16,
            workers=(1, 4, 8), credit_workers=4, timeout=900.):
    """prototype_store: ContentStore (or list of them) filled before the freeze (dev/cal/val objects only).
    prototype_docs: development records (pages, upload_context, format) for scoring-time comparison.
    workers: process counts timed for the parallel speedup; credit_workers (one of them) sets the
    instance credit. timeout: seconds allowed for each parallel pool phase (BenchmarkError if exceeded)."""
    from pipeline import DEFAULT_OCR
    workers = sorted(set(int(w) for w in workers) | {1})
    if credit_workers not in workers:
        raise BenchmarkError(f"credit_workers={credit_workers} must be one of the timed worker counts {workers}")
    stores = prototype_store if isinstance(prototype_store, (list, tuple)) else [prototype_store]
    items = [kv for st in stores for kv in st.values.items()]
    # Default-setting OCR only, so the prototype baseline matches the frozen run's English reads.
    ocr = [(k[4], sec) for k, (v, sec) in items if len(k) == 6 and k[2] == "ocr" and k[5] == DEFAULT_OCR and sec > 0]
    proto_fast = [sec for stage, sec in ocr if stage == "fast"]
    proto_deep = [sec for stage, sec in ocr if stage == "deep"]
    # Born-digital PDFs: visual container with native text on at least one page.
    proto_native = [sec for k, (v, sec) in items
                    if len(k) == 3 and k[2] == "native" and isinstance(v, dict) and v.get("visual")
                    and any(v["pages"]) and sec > 0]
    fast_imgs = [dense_page(200, seed+i) for i in range(6)]
    deep_imgs = [dense_page(300, seed+100+i) for i in range(4)]
    fast_single = _timed_single(fast_imgs)
    deep_single = _timed_single(deep_imgs, deep=True)
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for i in range(pages):
            p = Path(tmp)/f"p{i}.png"
            dense_page(200, seed+200+i).save(p)
            paths.append(str(p))
        rate = {w: _parallel(paths, w, timeout) for w in workers}
        pdf = Path(tmp)/"native.pdf"
        pdf.write_bytes(_native_pdf(seed))
        real_pages = extract.native(pdf)["pages"]
        native_times = []
        for _ in range(5):
            start = time.perf_counter()
            extract.native(pdf)
            native_times.append(time.perf_counter() - start)
    score_real = score_proto = None
    if model is not None and prototype_docs:
        def timed_score(pages_, ctx, fmt, k=5):
            model.score(pages_, ctx, fmt)
            t = []
            for _ in range(k):
                start = time.perf_counter(); model.score(pages_, ctx, fmt); t.append(time.perf_counter()-start)
            return statistics.median(t)
        score_real = timed_score(real_pages, "general", "pdf")
        score_proto = statistics.median(timed_score(d["pages"], d["upload_context"], d["format"], 3)
                                        for d in list(prototype_docs)[:30])
    speedup = {w: rate[w]/rate[1] for w in rate}
    credit = speedup[credit_workers]
    pf, pd_, pn = (statistics.median(x) if x else None for x in (proto_fast, proto_deep, proto_native))
    native_real = statistics.median(native_times)
    scaling = dict(
        fast=fast_single/pf if pf else 1., deep=deep_single/pd_ if pd_ else 1.,
        native=max(1., native_real/pn) if pn else 1.,
        decision=max(1., score_real/score_proto) if score_proto else 1.)
    return dict(
        host=dict(logical_cpus=os.cpu_count()),
        prototype_seconds=dict(fast_page_median=pf, deep_page_median=pd_, native_pdf_median=pn,
                               fast_pages_sampled=len(proto_fast), deep_pages_sampled=len(proto_deep)),
        production_size_seconds=dict(fast_page_a4_200dpi=fast_single, deep_page_a4_300dpi=deep_single,
                                     native_pdf_8_pages=native_real, score_8_page_text=score_real),
        prototype_scoring_seconds_median=score_proto,
        parallel_pages_per_second=rate, parallel_speedup=speedup, instance_credit=credit,
        size_scaling=scaling,
        production_scaling={k: v/credit for k, v in scaling.items()},
        per_instance=dict(fast_pages_per_hour=3600*credit/fast_single, deep_pages_per_hour=3600*credit/deep_single,
                          fast_inr_per_page=32/(3600*credit/fast_single), deep_inr_per_page=32/(3600*credit/deep_single)),
        workers_timed=workers, credit_workers=credit_workers, pool_timeout_seconds=timeout,
        method=__doc__.strip().splitlines()[0])


if __name__ == "__main__":
    import json
    from pipeline import ContentStore
    print(json.dumps(measure(ContentStore()), indent=2))
