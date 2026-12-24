import csv
import hashlib
import io
import json
import os
import secrets
import re
from datetime import date, datetime
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from statement_parser import parse_statement
from decimal import Decimal, InvalidOperation
from functools import wraps
from urllib.parse import urlparse

from authlib.integrations.flask_client import OAuth
from flask import Flask, flash, redirect, render_template, request, session, url_for, jsonify
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build

app = Flask(__name__)
app.secret_key = os.environ.get('FLASK_SECRET_KEY', '')
if not app.secret_key:
    raise RuntimeError('Set FLASK_SECRET_KEY')
app.config.update(PERMANENT_SESSION_LIFETIME=__import__('datetime').timedelta(hours=12), SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SECURE=os.getenv('COOKIE_SECURE','true').lower() == 'true', MAX_CONTENT_LENGTH=2*1024*1024)
BASE_URL = os.environ.get('BASE_URL','http://localhost:5000').rstrip('/')
ALLOWED_EMAILS = {e.strip().lower() for e in os.getenv('ALLOWED_EMAILS', os.getenv('ALLOWED_EMAIL','')).split(',') if e.strip()}
if not ALLOWED_EMAILS:
    raise RuntimeError('Set ALLOWED_EMAILS')
oauth = OAuth(app)
oauth.register(name='google', client_id=os.getenv('GOOGLE_CLIENT_ID'), client_secret=os.getenv('GOOGLE_CLIENT_SECRET'), server_metadata_url='https://accounts.google.com/.well-known/openid-configuration', client_kwargs={'scope':'openid email profile'})
HEADERS = ['id','date','type','category','description','amount','account','fingerprint','created_at']

def sheet():
    raw = os.environ.get('GOOGLE_SERVICE_ACCOUNT_JSON','')
    spreadsheet = os.environ.get('SPREADSHEET_ID','')
    if not raw or not spreadsheet:
        raise RuntimeError('Google Sheets credentials or spreadsheet ID missing')
    credentials = Credentials.from_service_account_info(json.loads(raw), scopes=['https://www.googleapis.com/auth/spreadsheets'])
    return build('sheets','v4',credentials=credentials,cache_discovery=False).spreadsheets().values(), spreadsheet

def read_rows():
    api, sid = sheet()
    values = api.get(spreadsheetId=sid,range='Transactions!A:I').execute().get('values',[])
    if not values:
        api.update(spreadsheetId=sid,range='Transactions!A1:I1',valueInputOption='RAW',body={'values':[HEADERS]}).execute()
        return []
    if values[0] != HEADERS:
        raise RuntimeError('Transactions sheet columns do not match expected header. See README.')
    return [dict(zip(HEADERS,row+['']*(len(HEADERS)-len(row)))) for row in values[1:] if row]

def append_rows(rows):
    if not rows:return
    api,sid=sheet()
    api.append(spreadsheetId=sid,range='Transactions!A:I',valueInputOption='RAW',insertDataOption='INSERT_ROWS',body={'values':[[r.get(k,'') for k in HEADERS] for r in rows]}).execute()

def comparable(row):
    """Stable comparison across old and new importer fingerprint versions."""
    import re
    description=re.sub(r'\s*\[Ref:\s*[^]]+\]\s*$', '', str(row.get('description','')),flags=re.I).strip().casefold()
    reference=re.search(r'\[Ref:\s*([^]]+)\]',str(row.get('description','')),re.I)
    return (str(row.get('date','')).strip(),str(row.get('type','')).strip().casefold(),
            str(row.get('account','')).strip().casefold(),str(Decimal(str(row.get('amount','0')).replace(',','')).quantize(Decimal('0.01'))),
            description,reference.group(1).strip().casefold() if reference else '')

def already_present(candidate,existing):
    """Match fingerprints, or compare bank fields for previously imported rows."""
    if candidate.get('fingerprint') and any(candidate['fingerprint']==r.get('fingerprint') for r in existing):
        return True
    key=comparable(candidate)
    for r in existing:
        other=comparable(r)
        # Exact fields, or a legacy row without a reference but identical description.
        if key==other or (key[:5]==other[:5] and (not key[5] or not other[5])):
            return True
    return False

ACCOUNT_HEADERS=['account','opening_balance','as_of_date']

def accounts_sheet():
    info=json.loads(os.environ['GOOGLE_SERVICE_ACCOUNT_JSON'])
    credentials=Credentials.from_service_account_info(info,scopes=['https://www.googleapis.com/auth/spreadsheets'])
    service=build('sheets','v4',credentials=credentials,cache_discovery=False)
    sid=os.environ['SPREADSHEET_ID']
    meta=service.spreadsheets().get(spreadsheetId=sid,fields='sheets(properties(title))').execute()
    if not any(x['properties']['title']=='Accounts' for x in meta.get('sheets',[])):
        service.spreadsheets().batchUpdate(spreadsheetId=sid,body={'requests':[{'addSheet':{'properties':{'title':'Accounts'}}}]}).execute()
        service.spreadsheets().values().update(spreadsheetId=sid,range='Accounts!A1:C1',valueInputOption='RAW',body={'values':[ACCOUNT_HEADERS]}).execute()
    return service.spreadsheets().values(),sid

def get_accounts():
    api,sid=accounts_sheet()
    rows=api.get(spreadsheetId=sid,range='Accounts!A:C').execute().get('values',[])
    if not rows:
        api.update(spreadsheetId=sid,range='Accounts!A1:C1',valueInputOption='RAW',body={'values':[ACCOUNT_HEADERS]}).execute()
        return []
    if rows[0]!=ACCOUNT_HEADERS:raise RuntimeError('Accounts sheet headers differ from expected account,opening_balance,as_of_date')
    return [dict(zip(ACCOUNT_HEADERS,r+['']*(3-len(r)))) for r in rows[1:] if r]

BUDGET_HEADERS=['month','amount','currency']

def budget_sheet():
    raw=os.environ['GOOGLE_SERVICE_ACCOUNT_JSON']
    creds=Credentials.from_service_account_info(json.loads(raw),scopes=['https://www.googleapis.com/auth/spreadsheets'])
    service=build('sheets','v4',credentials=creds,cache_discovery=False)
    sid=os.environ['SPREADSHEET_ID']
    meta=service.spreadsheets().get(spreadsheetId=sid,fields='sheets(properties(title))').execute()
    if not any(t['properties']['title']=='Budgets' for t in meta.get('sheets',[])):
        service.spreadsheets().batchUpdate(spreadsheetId=sid,body={'requests':[{'addSheet':{'properties':{'title':'Budgets'}}}]}).execute()
    api=service.spreadsheets().values()
    values=api.get(spreadsheetId=sid,range='Budgets!A:C').execute().get('values',[])
    if not values:
        api.update(spreadsheetId=sid,range='Budgets!A1:C1',valueInputOption='RAW',body={'values':[BUDGET_HEADERS]}).execute()
        values=[BUDGET_HEADERS]
    if values[0]!=BUDGET_HEADERS:
        raise RuntimeError('Budgets sheet must have headers: month,amount,currency')
    return api,sid,values

def get_budgets():
    _,_,values=budget_sheet()
    return [dict(zip(BUDGET_HEADERS,row+['']*(3-len(row)))) for row in values[1:] if row]

@app.context_processor
def inject_accounts():
    # Read-only pages still render if the Accounts tab is temporarily unavailable.
    context={'configured_accounts':[],'configured_budgets':[]}
    try:context['configured_accounts']=get_accounts()
    except Exception:app.logger.exception('Accounts read failed')
    try:context['configured_budgets']=get_budgets()
    except Exception:app.logger.exception('Budgets read failed')
    return context

def csrf():
    if 'csrf' not in session:session['csrf']=secrets.token_urlsafe(32)
    return session['csrf']
app.jinja_env.globals['csrf_token']=csrf

def new_submission_token():
    return URLSafeTimedSerializer(app.secret_key,salt='manual-add-v1').dumps(secrets.token_urlsafe(24))
app.jinja_env.globals['submission_token']=new_submission_token

def login_required(f):
    @wraps(f)
    def wrapper(*a,**kw):
        if session.get('email') not in ALLOWED_EMAILS:return redirect(url_for('login'))
        return f(*a,**kw)
    return wrapper

@app.post('/budgets/save')
@login_required
def save_month_budget():
    try:
        month=request.form.get('month','').strip()
        if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',month):raise ValueError('Invalid month')
        value=Decimal(request.form.get('amount',''))
        if not value.is_finite() or value<=0 or value>Decimal('999999999999'):raise ValueError('Invalid budget amount')
        api,sid,values=budget_sheet()
        matches=[i for i,row in enumerate(values) if i>0 and row and row[0]==month]
        if len(matches)>1:raise ValueError('Duplicate budget month found in sheet')
        record=[month,str(value.quantize(Decimal('0.01'))),'INR']
        if matches:
            n=matches[0]+1
            api.update(spreadsheetId=sid,range=f'Budgets!A{n}:C{n}',valueInputOption='RAW',body={'values':[record]}).execute()
        else:
            api.append(spreadsheetId=sid,range='Budgets!A:C',valueInputOption='RAW',insertDataOption='INSERT_ROWS',body={'values':[record]}).execute()
        flash('Monthly budget saved to Google Sheets.','success')
    except (ValueError,InvalidOperation) as exc:flash(str(exc),'error')
    except Exception:app.logger.exception('Budget save failed');flash('Unable to save budget.','error')
    return redirect(url_for('index'))

@app.post('/accounts/opening')
@login_required
def set_opening_balance():
    try:
        name=request.form.get('account','').strip()
        opening=Decimal(request.form.get('opening_balance',''))
        start=date.fromisoformat(request.form.get('as_of_date',''))
        if not name or len(name)>80 or not opening.is_finite() or abs(opening)>Decimal('999999999999'):
            raise ValueError('Invalid account name or opening balance')
        api,sid=accounts_sheet()
        values=api.get(spreadsheetId=sid,range='Accounts!A:C').execute().get('values',[])
        matches=[i for i,row in enumerate(values) if i>0 and row and row[0].casefold()==name.casefold()]
        if len(matches)>1:raise ValueError('Duplicate account definitions found; resolve in Google Sheets')
        new=[name,str(opening.quantize(Decimal('0.01'))),start.isoformat()]
        if matches:
            row_num=matches[0]+1
            api.update(spreadsheetId=sid,range=f'Accounts!A{row_num}:C{row_num}',valueInputOption='RAW',body={'values':[new]}).execute()
        else:
            api.append(spreadsheetId=sid,range='Accounts!A:C',valueInputOption='RAW',insertDataOption='INSERT_ROWS',body={'values':[new]}).execute()
        flash('Account opening balance saved.','success')
    except (ValueError,InvalidOperation) as e:flash('Account setup error: '+str(e),'error')
    except Exception:app.logger.exception('Account setup failed');flash('Unable to save account setup.','error')
    return redirect(url_for('index'))

def delete_transaction_by_id(identifier):
    # Delete a single matching row from the Transactions worksheet, not the entire range.
    credentials=Credentials.from_service_account_info(json.loads(os.environ['GOOGLE_SERVICE_ACCOUNT_JSON']),
        scopes=['https://www.googleapis.com/auth/spreadsheets'])
    service=build('sheets','v4',credentials=credentials,cache_discovery=False)
    sid=os.environ['SPREADSHEET_ID']
    metadata=service.spreadsheets().get(spreadsheetId=sid,fields='sheets(properties(sheetId,title))').execute()
    tabs=[x['properties'] for x in metadata.get('sheets',[]) if x['properties']['title']=='Transactions']
    if len(tabs)!=1:raise RuntimeError('Transactions worksheet missing')
    values=service.spreadsheets().values().get(spreadsheetId=sid,range='Transactions!A:A').execute().get('values',[])
    matches=[i for i,row in enumerate(values) if i>0 and row and row[0]==identifier]
    if len(matches)!=1:raise ValueError('Transaction not found or ID is not unique')
    idx=matches[0]
    service.spreadsheets().batchUpdate(spreadsheetId=sid,body={'requests':[{'deleteDimension':{
      'range':{'sheetId':tabs[0]['sheetId'],'dimension':'ROWS','startIndex':idx,'endIndex':idx+1}}}]}).execute()

@app.post('/transactions/delete')
@login_required
def delete_transaction():
    identifier=request.form.get('id','').strip()
    try:
        if not identifier:raise ValueError('Missing transaction ID')
        delete_transaction_by_id(identifier)
        flash('Transaction deleted from Google Sheets.')
    except ValueError as exc:flash(str(exc))
    except Exception:app.logger.exception('Delete failed');flash('Unable to delete transaction.')
    return redirect(url_for('index'))

@app.before_request
def check_csrf():
    if request.method == 'POST' and not secrets.compare_digest(request.form.get('csrf_token',''),session.get('csrf','')):
        return 'Invalid request token',403

@app.get('/login')
def login():
    if session.get('email') in ALLOWED_EMAILS:return redirect(url_for('index'))
    return render_template('login.html')

@app.get('/auth/google')
def auth_google():
    return oauth.google.authorize_redirect(BASE_URL + url_for('callback'))

@app.get('/auth/callback')
def callback():
    token=oauth.google.authorize_access_token()
    user=token.get('userinfo') or oauth.google.userinfo(token=token)
    if not user.get('email_verified') or user.get('email','').lower() not in ALLOWED_EMAILS:
        session.clear()
        return 'This Google account is not authorized.',403
    session.clear();session.permanent=True;session['email']=user['email'].lower()
    return redirect(url_for('index'))

@app.post('/logout')
@login_required
def logout():
    session.clear();return redirect(url_for('login'))

def normalize_amount(value):
    try:
        amount=Decimal(str(value).replace(',','').strip())
        if not amount.is_finite() or amount<=0 or amount>Decimal('999999999999'):raise ValueError()
        return str(amount.quantize(Decimal('0.01')))
    except (InvalidOperation,ValueError):raise ValueError('Amount must be a positive number')

def transaction(day,kind,category,description,amount,account, fingerprint=''):
    date.fromisoformat(day)
    if kind not in ('Income','Expense','Investment','Transfer','Investment Redemption','Refund'):raise ValueError('Invalid transaction type')
    if not category.strip() or not account.strip():raise ValueError('Category and account are required')
    return dict(id=secrets.token_hex(12),date=day,type=kind,category=category.strip()[:80],description=description.strip()[:300],amount=normalize_amount(amount),account=account.strip()[:80],fingerprint=fingerprint,created_at=datetime.utcnow().isoformat()+'Z')

def update_transaction_by_id(identifier, fields):
    """Update one existing row by stable ID; never rely on UI row order."""
    api, sid = sheet()
    values = api.get(spreadsheetId=sid, range='Transactions!A:I').execute().get('values', [])
    matches = [i for i, row in enumerate(values) if i > 0 and row and row[0] == identifier]
    if len(matches) != 1:
        raise ValueError('Transaction not found or ID is not unique')
    i = matches[0]
    original = dict(zip(HEADERS, values[i] + [''] * (len(HEADERS) - len(values[i]))))
    revised = transaction(*(fields.get(k, '') for k in ('date','type','category','description','amount','account')))
    revised['id'] = original['id']
    revised['created_at'] = original['created_at']
    revised['fingerprint'] = original['fingerprint']
    api.update(spreadsheetId=sid, range=f'Transactions!A{i+1}:I{i+1}',
               valueInputOption='RAW', body={'values': [[revised[k] for k in HEADERS]]}).execute()

@app.post('/transactions/edit')
@login_required
def edit_transaction():
    try:
        identifier = request.form.get('id', '').strip()
        if not identifier: raise ValueError('Missing transaction ID')
        update_transaction_by_id(identifier, request.form)
        flash('Transaction updated successfully.', 'success')
    except (ValueError, InvalidOperation) as exc:
        flash(str(exc), 'error')
    except Exception:
        app.logger.exception('Transaction edit failed')
        flash('Could not update transaction.', 'error')
    return redirect(url_for('index'))

@app.post('/transactions/batch')
@login_required
def add_batch():
    try:
        token = request.form.get('submission_token', '')
        nonce = URLSafeTimedSerializer(app.secret_key, salt='manual-add-v1').loads(token, max_age=3600)
        items = json.loads(request.form.get('batch_rows', ''))
        if not isinstance(items, list) or not 1 <= len(items) <= 100:
            raise ValueError('Batch must contain 1 to 100 transactions')
        fields = ('date','type','category','description','amount','account')
        rows = []
        for i, item in enumerate(items):
            if not isinstance(item, dict): raise ValueError(f'Row {i+1}: invalid data')
            try:
                row = transaction(*(str(item.get(k, '')) for k in fields))
            except (ValueError, InvalidOperation) as exc:
                raise ValueError(f'Row {i+1}: {exc}') from exc
            row['fingerprint'] = 'batch:' + hashlib.sha256((session['email']+'|'+nonce+'|'+str(i)).encode()).hexdigest()
            rows.append(row)
        existing = {r.get('fingerprint') for r in read_rows()}
        # A retry after a partially successful request adds only missing rows.
        fresh = [r for r in rows if r['fingerprint'] not in existing]
        append_rows(fresh)
        message = f'Saved {len(fresh)} transactions. {len(rows)-len(fresh)} already saved.'
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest': return jsonify(ok=True, message=message)
        flash(message, 'success')
    except (ValueError, InvalidOperation, BadSignature, SignatureExpired, json.JSONDecodeError) as exc:
        message = 'Batch not saved: ' + str(exc)
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest': return jsonify(ok=False, message=message), 400
        flash(message, 'error')
    except Exception:
        app.logger.exception('Batch save failed')
        message = 'Batch save failed. Check transactions before retrying.'
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest': return jsonify(ok=False, message=message), 503
        flash(message, 'error')
    return redirect(url_for('index'))

@app.get('/')
@login_required
def index():
    try:rows=read_rows()
    except Exception:
        app.logger.exception('Google Sheets read failed');return 'Unable to access spreadsheet. Check server configuration and sheet permissions.',503
    income=sum(Decimal(r['amount']) for r in rows if r['type']=='Income')
    expense=sum(Decimal(r['amount']) for r in rows if r['type']=='Expense')
    return render_template('index.html',rows=list(reversed(rows)),income=income,expense=expense,balance=income-expense)

@app.post('/add')
@login_required
def add():
    try:
        token=request.form.get('submission_token','')
        nonce=URLSafeTimedSerializer(app.secret_key,salt='manual-add-v1').loads(token,max_age=3600)
        row=transaction(*(request.form.get(k,'') for k in ('date','type','category','description','amount','account')))
        row['fingerprint']='manual:'+hashlib.sha256((session.get('email','')+'|'+nonce).encode()).hexdigest()
        if any(r.get('fingerprint')==row['fingerprint'] for r in read_rows()):
            flash('This transaction was already saved. No duplicate added.','info')
        else:
            append_rows([row]);flash('Transaction saved successfully.','success')
    except (ValueError,BadSignature,SignatureExpired) as e:flash('Invalid or expired submission. Reload and try again.','error')
    except Exception:app.logger.exception('Save failed');flash('Could not save transaction. Check configuration.','error')
    return redirect(url_for('index'))

def signed_preview(rows):
    return URLSafeTimedSerializer(app.secret_key, salt='universal-import-v2').dumps(rows)

@app.post('/import/preview')
@login_required
def import_preview():
    upload=request.files.get('file')
    if not upload or not upload.filename.lower().endswith(('.csv','.xls','.xlsx')):
        flash('Choose a CSV, XLS, or XLSX statement');return redirect(url_for('index'))
    try:
        source,parsed=parse_statement(upload.filename,upload.read(),request.form.get('account',''))
        existing=read_rows()
        seen=[];unique=[];duplicates=0
        for r in parsed:
            # Reference-based dedupe when available. Otherwise match transaction contents,
            # with a warning that genuinely identical repeated transactions need review.
            key='|'.join([r['account'].strip().lower(),r['timestamp'],r['type'],r['amount'],
                          r['reference'] or r['description']])
            fp=hashlib.sha256(key.encode()).hexdigest()
            if already_present(r,existing) or already_present(r,seen):duplicates+=1;continue
            seen.append(r)
            item=transaction(r['date'],r['type'],r['category'],r['description'],r['amount'],r['account'],fp)
            unique.append(item)
        allrows=read_rows()
        inc=sum(Decimal(r['amount']) for r in allrows if r['type']=='Income')
        exp=sum(Decimal(r['amount']) for r in allrows if r['type']=='Expense')
        incoming=sum(Decimal(r['amount']) for r in unique if r['type']=='Income')
        outgoing=sum(Decimal(r['amount']) for r in unique if r['type']=='Expense')
        return render_template('index.html',rows=list(reversed(allrows)),income=inc,
                               expense=exp,balance=inc-exp,import_preview=unique,
                               import_token=signed_preview(unique),import_duplicates=duplicates,
                               import_income=incoming,import_expense=outgoing,import_source=source)
    except (ValueError,UnicodeDecodeError,csv.Error) as e:flash('Import preview error: '+str(e))
    except Exception:app.logger.exception('Preview failed');flash('Unable to preview statement. Check file and configuration.')
    return redirect(url_for('index'))

@app.post('/import/confirm')
@login_required
def import_confirm():
    try:
        rows=URLSafeTimedSerializer(app.secret_key,salt='universal-import-v2').loads(
            request.form.get('import_token',''),max_age=900)
        if not isinstance(rows,list) or len(rows)>500:raise ValueError('Invalid import payload')
        if any(not isinstance(r,dict) or set(r)!=set(HEADERS) or r['type'] not in ('Income','Expense') for r in rows):
            raise ValueError('Invalid transaction fields')
        existing=read_rows()
        fresh=[]
        for r in rows:
            if not already_present(r,existing) and not already_present(r,fresh):fresh.append(r)
        append_rows(fresh)
        flash(f'Imported {len(fresh)} transactions. {len(rows)-len(fresh)} already existed. Review transfers/refunds and categories.')
    except (BadSignature,SignatureExpired,ValueError):flash('Import preview expired or invalid. Upload again.')
    except Exception:app.logger.exception('Confirm failed');flash('Could not save transactions.')
    return redirect(url_for('index'))

if __name__=='__main__':app.run(debug=False)
