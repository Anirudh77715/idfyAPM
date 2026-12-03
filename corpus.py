"""Deterministic, privacy-preserving bank intake benchmark. No source files needed."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import random
import shutil
import uuid
import zipfile
from email.message import EmailMessage
from email.policy import SMTP
from pathlib import Path

import fitz
import numpy as np
import pandas as pd
from docx import Document
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from pptx import Presentation
from pptx.util import Inches, Pt

from build_manifest import fingerprint
from settings import CLASSES


# Headings express visible document semantics; no manifest labels, IDs, paths or template names
# are embedded in the body or used as classifier inputs. All names/numbers below are fictitious.
# Each entry provides four heading variants, subject-specific fields and an operative clause.
SCHEMAS = [
    ("Account activity advice|Deposit ledger extract|Savings account activity|Monthly transaction summary",
     "Opening balance|Value date|Debit transaction|Credit transaction|Closing balance",
     "Credits and debits are posted to the deposit account on the value date."),
    ("Service engagement instrument|Mutual obligations|Terms of supply|Consultancy agreement",
     "Contracting parties|Consideration|Governing law|Termination notice|Effective date",
     "Each party shall perform the covenants agreed in consideration of the services."),
    ("Passport|Driving licence|Aadhaar credential|Passport",
     "Issuing authority|Document holder|Date of birth|Residential address|Validity",
     "Issued to the named holder for presentation to an authorised verifier."),
    ("Passport|Driving licence|Aadhaar credential|Passport",
     "Issuing authority|Document holder|Date of birth|Residential address|Validity",
     "Issued to the named holder for presentation to an authorised verifier."),
    ("Term finance request|Borrower proposal|Secured advance request|Instalment finance proposal",
     "Loan purpose|Principal requested|Repayment tenure|Instalment amount|Borrower declaration",
     "Please assess the requested loan principal and the monthly repayment schedule."),
    ("Payroll advice|Employee earnings advice|Monthly remuneration|Pay period advice",
     "Pay period|Employee reference|Basic pay|Gross earnings|Net pay",
     "Net pay is gross earnings less deductions and employee contributions."),
    ("E-filing acknowledgement|Income tax verification|Return verification|ITR-V",
     "Assessment year|Taxable income|ITR-V acknowledgement|Tax paid|Return filing date",
     "The declarant verifies the income tax return for the assessment year."),
    ("Sale deed|Title search report|Immovable property valuation|Mortgage valuation report",
     "Survey number|Parcel boundary|Title holder|Market value|Encumbrance",
     "The title search identifies the parcel by survey number and records the boundary."),
    ("Revolving credit request|New card enrolment|Card issuance request|Cardholder enrolment",
     "Requested card|Card variant|Credit limit requested|Annual fee|Applicant declaration",
     "Please issue the selected credit card subject to eligibility and consent."),
    ("Monthly billing advice|Card account billing|Cardholder billing summary|Revolving facility bill",
     "Billing cycle|Minimum amount due|Credit limit|Payment due date|Card purchases",
     "Pay at least the minimum amount due for this billing cycle."),
    ("Secondary school examination|Matriculation result|Secondary certificate|Board exam results",
     "Class X|Secondary school examination|Subject code|Theory marks|Grade awarded",
     "The board certifies completion of the secondary school examination at Class X level."),
    ("Senior school certificate|Higher secondary results|Senior secondary examination|Board exam results",
     "Class XII|Senior secondary examination|Subject code|Practical marks|Grade awarded",
     "The board certifies completion of the senior secondary examination at Class XII level."),
    ("Extract of directors' minutes|Memorandum of association|Articles of association|Certified directors' resolution",
     "Board resolution|Meeting quorum|Resolved that|Directors present|Certified extract",
     "Resolved that the company adopts the resolution recorded in the directors' minutes."),
    ("Indirect tax filing|Registered taxable person|Outward supplies filing|Goods and services tax filing",
     "GSTR-3B|GSTIN|Tax period|Output tax|Input tax credit",
     "Outward taxable supplies and eligible input tax credit are declared for the tax period."),
    ("Annual accounts and opinion|Independent auditor's report|Statement of financial position|Annual financial report",
     "Independent auditor|Balance sheet|Profit and loss|Audit opinion|Reporting period",
     "In our opinion the attached statements give a true and fair view of the financial position."),
]

PAIRS = {0:9, 9:0, 1:7, 7:1, 4:8, 8:4, 10:11, 11:10, 12:1, 14:6, 6:14, 13:14}
TABULAR = {0, 5, 6, 9, 10, 11, 13, 14}
SPLITS = ("dev",)*4 + ("cal",)*2 + ("val",)*3 + ("test",)*3
# Twelve independently written form layouts. Layout identity is shared across all classes
# within a family group and never reused in another split.
LAYOUTS = [
    ("Issued record", "Registered entries", "Countersigned by records desk"),
    ("Branch copy", "Schedule of particulars", "End of schedule"),
    ("Advice enclosed", "Details provided", "Acknowledged on receipt"),
    ("File note", "Recorded items", "Registry verification complete"),
    ("Certified copy", "Material particulars", "Certified by issuing office"),
    ("Office record", "Items for examination", "Responsible officer attestation"),
    ("Correspondence", "Supporting details", "Filed with the records department"),
    ("Transaction packet", "Schedule enclosed", "Document custody recorded"),
    ("Extract from register", "Particulars confirmed", "Checked against original entry"),
    ("Intake enclosure", "Filed particulars", "Verified for filing"),
    ("Submission summary", "Certified entries", "Retain with original submission"),
    ("Official extract", "Numbered entries", "Signed for the issuing office"),
    # Families 12-14: written after the benchmark was frozen, for the fresh test set only
    # (scripts/fresh_test.py). The benchmark (families 0-11) never uses them.
    ("Customer file copy", "Recorded particulars", "Generated for verification purposes"),
    ("Document register entry", "Listed details", "Valid with the issuing office seal"),
    ("Scanned record", "Captured fields", "Copy retained by the receiving branch"),
]
FRESH_FAMILIES = (12, 13, 14)

def _uid():
    raise AssertionError("Use deterministic IDs")


def _parts(c, family, n, rng):
    titles, keys, clause = SCHEMAS[c]
    fields = keys.split("|")
    title = titles.split("|")[(family+n) % 4]
    ref = f"EX-{rng.randrange(100000,999999)}"
    date = f"{rng.randrange(1,28):02d}/{rng.randrange(1,13):02d}/2024"
    money = f"INR {rng.randrange(11,900):,},000"
    value = {
        "Opening balance":money,"Value date":date,"Debit transaction":"Clearing transfer 540",
        "Credit transaction":"Deposit advice 820","Closing balance":money,"Governing law":"India",
        "Contracting parties":"Example Entity and Demo Trust","Consideration":money,
        "Termination notice":"Thirty days in writing","Effective date":date,
        "Issuing authority":"Demonstration Registry","Document holder":"Fictional Citizen",
        "Date of birth":"01/01/1990","Residential address":"Illustration Lane, Sample District",
        "Validity":"2031","Loan purpose":"Equipment purchase","Principal requested":money,
        "Repayment tenure":"36 months","Instalment amount":"INR 3,400","Borrower declaration":"Consent given",
        "Pay period":date[3:],"Employee reference":ref,"Basic pay":money,"Gross earnings":money,"Net pay":money,
        "Assessment year":"2024-25","Taxable income":money,"ITR-V acknowledgement":ref,"Tax paid":money,
        "Return filing date":date,"Survey number":ref,"Parcel boundary":"East: service road",
        "Title holder":"Illustration Trust","Market value":money,"Encumbrance":"Search recorded",
        "Requested card":"Domestic credit card","Card variant":"Standard","Credit limit requested":money,
        "Annual fee":"INR 500","Applicant declaration":"Consent to issue","Billing cycle":"1 to 30 June",
        "Minimum amount due":"INR 850","Credit limit":money,"Payment due date":date,"Card purchases":"INR 7,290",
        "Class X":"Board examination","Class XII":"Board examination","Secondary school examination":"Passed",
        "Senior secondary examination":"Passed","Subject code":"MAT","Theory marks":"81","Practical marks":"22",
        "Grade awarded":"B","Board resolution":ref,"Meeting quorum":"Present","Resolved that":"Motion carried",
        "Directors present":"Three","Certified extract":date,"GSTR-3B":"Filed","GSTIN":"TEST-NONVALID",
        "Tax period":date[3:],"Output tax":money,"Input tax credit":money,"Independent auditor":"Example Audit Office",
        "Balance sheet":money,"Profit and loss":money,"Audit opinion":"Unmodified","Reporting period":"FY 2023-24",
    }
    rng.shuffle(fields)
    variant = LAYOUTS[family]
    items = [f"{k}: {value[k]}" for k in fields]
    detail_formats = (
        lambda: [title.upper(), variant[0], f"Reference {ref}", *items, clause],
        lambda: [variant[0], title, f"Date {date}", clause, *items, f"Entry {ref}"],
        lambda: [title, f"Reference {ref} / {date}", variant[1], *[f"{i}. {s}" for i,s in enumerate(items,1)], clause],
        lambda: [title, f"Entry {ref}", *items[:2], clause, variant[1], *items[2:]],
        lambda: [variant[0], f"Subject: {title}", f"Certified on {date} ({ref})", *items, clause],
        lambda: [title, clause, f"Register entry {ref}", *[s.replace(": ","  |  ") for s in items], variant[2]],
        lambda: [f"Re: {title}", f"Filing date {date}", clause, variant[1], *items, ref],
        lambda: [title.upper(), f"Packet {ref}", *items[:3], variant[1], *items[3:], clause],
        lambda: [variant[0], title, f"As at {date}", *[f"{i:02d}  {s}" for i,s in enumerate(items,1)], f"Entry {ref}"],
        lambda: [title, f"Submission {ref}", variant[1], *[s.replace(": "," - ") for s in items], variant[2]],
        lambda: [variant[0], f"Matter: {title}", clause, *items, f"Filed {date} / {ref}"],
        lambda: [f"{title} / {variant[0]}", f"Serial {ref}", *[f"Item {i}   {s}" for i,s in enumerate(items,1)], clause],
        # Fresh-test families 12-14.
        lambda: [f"{variant[0]} - {title}", f"Ref. {ref} dated {date}", *[s.replace(": ", " : ") for s in items],
                 clause, variant[2]],
        lambda: [title, variant[1], *[f"({chr(97+i)}) {s}" for i,s in enumerate(items)], f"Record {ref}", clause],
        lambda: [f"{title} ({ref})", clause, *[s.replace(": ", " = ") for s in items], f"{variant[0]} / {date}"],
    )
    body = detail_formats[family]()
    if c in PAIRS and n in {2,5}:
        related = SCHEMAS[PAIRS[c]][0].split("|")[n%4]
        body.append(f"Cross-reference only: {related}.")
    return body, [title, f"Continuation {ref}", clause, *items[0:2], variant[2]]


def _layout_page(lines, family):
    """Use PIL's shipped font and fit long rows inside the page."""
    import textwrap
    image = Image.new("L", (760, 910), 255)
    draw = ImageDraw.Draw(image)
    y = 40 + 8*(family%3)
    x = 36 + 5*(family%6)
    for i, line in enumerate(lines):
        font = ImageFont.load_default(size=(21 if i==0 else 17))
        for part in textwrap.wrap(line, width=67):
            draw.text((x,y),part,font=font,fill=20)
            y+=28
        if i == 0:
            draw.line((x, y+2, 700, y+2), fill=115)
            y+=18
    return image


def _raster(lines, family, kind, seed):
    img = _layout_page(lines,family)
    if not lines:
        # A scanned blank page still carries faint sensor noise, so blank scans from
        # different uploads are not byte-identical. Pixel values stay >= 250 (blank to OCR).
        noise = np.random.default_rng(seed).integers(250, 256, (img.height, img.width), dtype=np.uint8)
        return Image.fromarray(noise)
    if kind == "rotated":
        img = img.transpose(Image.Transpose.ROTATE_90)
    elif kind == "low_resolution":
        img = img.resize((415, 500),Image.Resampling.LANCZOS)
    elif kind == "partial_blur":
        box=(0,145,img.width,215)
        img.paste(img.crop(box).filter(ImageFilter.GaussianBlur(2.5)),box)
    elif kind == "noisy":
        noise = np.random.default_rng(seed).normal(0,10,(img.height,img.width))
        img=Image.fromarray(np.clip(np.asarray(img)+noise,0,255).astype("uint8"))
    return img


def _stable_zip(raw):
    output=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as src, zipfile.ZipFile(output,"w",zipfile.ZIP_DEFLATED) as dst:
        for name in src.namelist():
            payload=src.read(name)
            if name == "docProps/core.xml":
                import re
                payload=re.sub(rb">\d{4}-\d\d-\d\dT[\d:.+-]+Z?<",b">2024-01-01T00:00:00Z<",payload)
            info=zipfile.ZipInfo(name,date_time=(2024,1,1,0,0,0))
            info.compress_type=zipfile.ZIP_DEFLATED
            dst.writestr(info,payload)
    return output.getvalue()


def _write(path, fmt, pages, family, scan, degradation, seed, special):
    stream=io.BytesIO()
    if fmt=="pdf":
        with fitz.open() as doc:
            for i, lines in enumerate(pages):
                raster = scan=="image_only" or (scan=="mixed" and i>0)
                img=_raster(lines,family,degradation,seed+i) if raster else None
                w,h=(572,684) if img is None or img.width < img.height else (684,572)
                page=doc.new_page(width=w,height=h)
                if raster:
                    buf=io.BytesIO(); img.save(buf,format="PNG")
                    page.insert_image(page.rect,stream=buf.getvalue())
                else:
                    page.insert_textbox(fitz.Rect(30,35,550,650),"\n".join(lines),fontsize=11,
                                        lineheight=1.45)
            data=doc.tobytes(garbage=2,deflate=True,no_new_id=True)
        if special=="encrypted":
            from pypdf import PdfReader,PdfWriter
            writer=PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
            writer.encrypt("private-example",algorithm="RC4-40")
            writer.write(stream); data=stream.getvalue()
        path.write_bytes(data)
    elif fmt in {"jpg","png","tiff"}:
        mats=[_raster(lines,family,degradation,seed+i) for i,lines in enumerate(pages)]
        if fmt=="tiff":
            mats[0].save(path,save_all=True,append_images=mats[1:],compression="tiff_deflate")
        else:
            mats[0].save(path)
    elif fmt=="docx":
        doc=Document()
        doc.add_heading(pages[0][0],0)
        tbl=doc.add_table(rows=0,cols=2)
        for line in pages[0][1:]:
            if ": " in line:
                cells=tbl.add_row().cells
                cells[0].text,cells[1].text=line.split(": ",1)
            else:
                doc.add_paragraph(line)
        doc.save(stream); path.write_bytes(_stable_zip(stream.getvalue()))
    elif fmt=="xlsx":
        wb=Workbook()
        for i,lines in enumerate(pages):
            ws=wb.active if i==0 else wb.create_sheet()
            ws.title="Schedule" if i==0 else "Notes"
            for line in lines:
                ws.append(line.split(": ",1))
        wb.save(stream); path.write_bytes(_stable_zip(stream.getvalue()))
    elif fmt=="pptx":
        deck=Presentation()
        for lines in pages:
            slide=deck.slides.add_slide(deck.slide_layouts[6])
            box=slide.shapes.add_textbox(Inches(.4), Inches(.4), Inches(9), Inches(6.5))
            box.text_frame.text="\n".join(lines)
            for p in box.text_frame.paragraphs: p.font.size=Pt(15)
        deck.save(stream); path.write_bytes(_stable_zip(stream.getvalue()))
    elif fmt=="eml":
        mail=EmailMessage(policy=SMTP)
        mail["Subject"]="Documents for processing"
        mail["From"]="desk@example.invalid"
        mail["To"]="intake@example.invalid"
        mail.set_content("Please process the enclosed primary document.")
        mail.add_attachment("\n".join(pages[0]).encode(),maintype="text",subtype="plain",filename="primary.txt")
        if special=="bundle":
            mail.add_attachment(b"Consultancy agreement. Consideration and governing law. Termination notice.",
                                maintype="text",subtype="plain",filename="second.txt")
        mail.set_boundary(f"----fixture{seed}")
        path.write_bytes(mail.as_bytes())
    elif fmt=="csv":
        with path.open("w",encoding="utf-8",newline="") as f:
            csv.writer(f).writerows(line.split(": ",1) for line in pages[0])
    else:
        path.write_text("\n".join(pages[0]), encoding="utf-8")


def _plan(c,f,n):
    # Stagger format assignments so file type alone cannot identify a class or split.
    index=(3*c + f + n) % 14
    fmt=["pdf","pdf","docx","jpg","eml","pdf","txt","png","pdf","tiff","pdf",
         "xlsx" if c in TABULAR else "docx","csv" if c in TABULAR else "eml","pptx"][index]
    scan=("image_only" if (fmt in {"png","jpg","tiff"} or index==8) else
          "mixed" if index==10 else "native")
    degradation=("clean","clean","low_resolution","partial_blur","noisy","rotated")[(c+2*f+n)%6] if scan!="native" else "clean"
    return fmt,scan,degradation


def build_dataset(root,seed,families=None,split=None):
    """Generate files, build the free inventory from their bytes, then attach benchmark-only truth.
    Default: the benchmark (families 0-11, split by SPLITS). families/split: a separate set built the same
    way from other layout families (the fresh test set uses FRESH_FAMILIES with split "fresh_test")."""
    root=Path(root).resolve()
    objects=root/"objects"
    objects.mkdir(parents=True,exist_ok=True)
    rows=[]
    seq=random.Random(seed)
    plan=[(f,SPLITS[f]) for f in range(len(SPLITS))] if families is None else [(f,split) for f in families]
    for family,split in plan:
        for c,label in enumerate(CLASSES):
            for n in range(7):
                rngseed=seq.getrandbits(32)
                rng=random.Random(rngseed)
                content,closing=_parts(c,family,n,rng)
                fmt,scan,deg=_plan(c,family,n)
                special=""
                if (family in {1,4,6,9,12}) and n==6:
                    if c==5:
                        fmt,scan,deg,special="pdf","native","clean","encrypted"
                    if c==9:
                        fmt,scan,deg,special="eml","native","clean","bundle"
                    if c==8:
                        fmt,scan,deg,special="pdf","image_only","clean","blank"
                pages=[content]
                if fmt in {"pdf","tiff","pptx","xlsx"}:
                    pages=[content,closing]
                    if fmt in {"pdf","tiff"} and (n%3==0 or scan=="mixed"):
                        # Interior evidence is necessary when both boundaries are generic.
                        pages=[["Submission cover", "Documents enclosed for processing."],content,closing,[]]
                if special=="blank":
                    pages=[[]]
                context=("identity_check" if c==2 else "residence_check" if c==3 else "general")
                if c in {2,3} and family in {1,4,7,10,13} and n==4:
                    context="general"
                near_id=uuid.UUID(int=rng.getrandbits(128)).hex
                obj_id=uuid.UUID(int=rng.getrandbits(128)).hex
                wrong_suffix=(" - invoice" if n==3 else "")
                path=objects/f"{obj_id}{wrong_suffix}.{fmt}"
                _write(path,fmt,pages,family,scan,deg,rngseed,special)
                checksum,_=fingerprint(path)
                base=dict(document_id=obj_id, original_object_id=obj_id, checksum=checksum,
                          duplicate_group_id=checksum, near_duplicate_group_id=near_id,
                          template_family_id=f"layout-{family:02d}",true_class=label,format=fmt,
                          number_of_pages=len(pages),scan_status=scan,upload_context=context,
                          degradation_type=special or deg,split=split,path=str(path),size_bytes=path.stat().st_size)
                rows.append(base)
                if n==1:
                    new_id=uuid.UUID(int=rng.getrandbits(128)).hex
                    new_path=objects/f"{new_id}.{fmt}"
                    shutil.copyfile(path,new_path)
                    dup=dict(base,document_id=new_id,original_object_id=new_id,path=str(new_path))
                    if c in {2,3}:
                        dup.update(true_class=CLASSES[5-c],upload_context="residence_check" if c==2 else "identity_check")
                    rows.append(dup)
    frame=pd.DataFrame(rows).sample(frac=1,random_state=seed).reset_index(drop=True)
    frame.to_csv(root/"manifest.csv",index=False)
    return frame


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--seed",type=int,default=2718)
    args=parser.parse_args()
    print(build_dataset(args.output,args.seed).groupby(["split","format"]).size())
