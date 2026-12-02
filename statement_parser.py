"""Conservative, bank-neutral CSV/XLS/XLSX transaction extractor.
Never silently save unrecognized layouts or ambiguous amounts.
"""
import csv
import io
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd

ALIASES = {
 'date': {'transactiondate','date','txndate','postingdate','trandate','transactiondatetime'},
 'description': {'description','details','narration','particulars','transactiondetails','remarks','transactionremarks'},
 'reference': {'chqrefno','chqrefnumber','refno','refchequeno','referenceno','referencenumber','chequeno','chqno','utrno'},
 'amount': {'amount','transactionamount','txnamount'},
 'direction': {'drcr','debitcredit','crdr','transactiontype'},
 'debit': {'debit','withdrawal','withdrawalamount','debitamount','dramount'},
 'credit': {'credit','deposit','depositamount','creditamount','cramount'},
 'balance': {'balance','closingbalance','runningbalance'},
 'type': {'type'},
 'category': {'category'},
 'account': {'account'},
}

def norm(s):return re.sub(r'[^a-z0-9]','',str(s or '').strip().lower())

def read_grid(filename, blob):
 ext=Path(filename).suffix.lower()
 if ext=='.csv':
  try: text=blob.decode('utf-8-sig')
  except UnicodeDecodeError: text=blob.decode('cp1252')
  rows=list(csv.reader(io.StringIO(text)))
  return [('CSV',rows)]
 if ext in ('.xlsx','.xls'):
  engine='xlrd' if ext=='.xls' else 'openpyxl'
  book=pd.read_excel(io.BytesIO(blob),sheet_name=None,header=None,dtype=object,engine=engine,keep_default_na=False)
  return [(name,frame.fillna('').values.tolist()) for name,frame in book.items()]
 raise ValueError('Only CSV, XLS and XLSX are supported')

def header_map(row):
 mapping={}
 for i,cell in enumerate(row):
  key=norm(cell)
  if not key:continue
  for field,aliases in ALIASES.items():
   if key in aliases and field not in mapping:mapping[field]=i
 return mapping

def detect_header(sheets):
 options=[]
 for sheet_name,grid in sheets:
  for i,row in enumerate(grid[:150]):
   mapping=header_map(row)
   valid=('date' in mapping and 'description' in mapping and
          (('amount' in mapping and ('direction' in mapping or 'type' in mapping)) or
           ('debit' in mapping and 'credit' in mapping)))
   if valid:options.append((len(mapping),sheet_name,i,mapping,grid))
 if not options:raise ValueError('Could not recognize transaction columns. Supported: Date + Description + Debit/Credit, or Amount + Dr/Cr.')
 options.sort(key=lambda x:x[0],reverse=True)
 _,name,row,mapping,grid=options[0]
 return name,row,mapping,grid

def value(row,mapping,key):
 idx=mapping.get(key)
 return row[idx] if idx is not None and idx<len(row) else ''

def empty(v):return v is None or str(v).strip()=='' or str(v).strip().lower()=='nan'

def amount(v):
 if empty(v):return None
 text=str(v).replace(',','').replace('₹','').strip()
 negative=text.startswith('-') or (text.startswith('(') and text.endswith(')'))
 text=text.strip('()- ').strip()
 try:n=Decimal(text)
 except InvalidOperation:raise ValueError('Amount is not numeric')
 if not n.is_finite() or n<0 or n>Decimal('999999999999'):raise ValueError('Invalid amount')
 if negative:raise ValueError('Negative amounts need explicit review')
 return n.quantize(Decimal('0.01'))

def parse_date(v):
 if isinstance(v,(datetime,date)):return v.strftime('%Y-%m-%d'),v.isoformat()
 if isinstance(v,(int,float)) and 20000<float(v)<90000:
  d=datetime(1899,12,30)+timedelta(days=float(v));return d.date().isoformat(),d.isoformat()
 text=str(v).strip()
 for fmt in ('%d-%m-%Y %H:%M:%S','%d-%m-%Y %H:%M','%d/%m/%Y %H:%M:%S','%d/%m/%Y %H:%M','%d-%m-%Y','%d/%m/%Y','%Y-%m-%d %H:%M:%S','%Y-%m-%d'):
  try:
   d=datetime.strptime(text,fmt);return d.date().isoformat(),d.isoformat()
  except ValueError:pass
 raise ValueError('Unrecognized transaction date: '+text[:30])

def parse_statement(filename, blob, account):
 account=account.strip()
 if not account or len(account)>80:raise ValueError('Enter an account label (maximum 80 characters)')
 name,header,mapping,grid=detect_header(read_grid(filename,blob))
 results=[]
 for lineno,row in enumerate(grid[header+1:],header+2):
  first=' '.join(str(v).strip() for v in row[:3] if not empty(v)).lower()
  if any(marker in first for marker in ('statement summary','closing balance as on','important note','brought forward')):break
  dt=value(row,mapping,'date')
  desc=value(row,mapping,'description')
  if empty(dt) and empty(desc):continue
  if empty(dt):
   # Some exports include multi-line description rows, but without a date we cannot safely infer linkage.
   raise ValueError(f'{name} row {lineno}: missing date; please review statement layout')
  day,timestamp=parse_date(dt)
  if empty(desc):raise ValueError(f'{name} row {lineno}: missing description')
  kind=None
  if 'debit' in mapping and 'credit' in mapping:
   dr=amount(value(row,mapping,'debit'));cr=amount(value(row,mapping,'credit'))
   if dr and cr:raise ValueError(f'{name} row {lineno}: both debit and credit contain amounts')
   if dr and dr>0:kind='Expense';n=dr
   elif cr and cr>0:kind='Income';n=cr
   else:raise ValueError(f'{name} row {lineno}: no debit or credit amount')
  else:
   n=amount(value(row,mapping,'amount'))
   if n is None or n==0:raise ValueError(f'{name} row {lineno}: missing/zero amount')
   indicator=str(value(row,mapping,'direction') or value(row,mapping,'type')).strip().lower()
   if indicator in ('dr','debit','expense','withdrawal'):kind='Expense'
   elif indicator in ('cr','credit','income','deposit'):kind='Income'
   else:raise ValueError(f'{name} row {lineno}: unknown Dr/Cr indicator: {indicator}')
  reference=str(value(row,mapping,'reference') or '').strip()
  category=str(value(row,mapping,'category') or 'Uncategorized').strip()
  if not category:category='Uncategorized'
  # Preserve bank reference where present, without storing personal account metadata.
  description=str(desc).strip()
  if reference:description += ' [Ref: '+reference+']'
  results.append(dict(date=day,timestamp=timestamp,type=kind,category=category,
                      description=description,amount=str(n),account=account,reference=reference))
  if len(results)>500:raise ValueError('Maximum 500 transactions per upload')
 if not results:raise ValueError('No transactions found')
 return name,results
