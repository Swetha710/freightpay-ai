import {test,expect} from '@playwright/test';
import {readFileSync} from 'node:fs';
import path from 'node:path';

test('all workspace navigation and reports use real APIs',async({page})=>{
 const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));await page.goto('/');
 await expect(page.getByRole('heading',{name:'A clearer view of every invoice.'})).toBeVisible();
 await expect(page.getByRole('heading',{name:'Supplier activity & exposure'})).toBeVisible();
 await page.screenshot({path:'../docs/screenshots/enterprise-overview.png',fullPage:true});
 const routes=[['Process invoice','From invoice to informed decision.'],['Invoice queue','Invoice queue'],['Purchase orders','Purchase orders'],['Workflow history','Workflow history'],['Policies','Clear rules. Consistent decisions.'],['Demo center','Six invoices. Real operational decisions.']];
 for(const[name,heading]of routes){await page.getByRole('navigation').getByRole('link',{name,exact:true}).click();await expect(page.getByRole('heading',{name:heading,exact:true})).toBeVisible()}
 await expect(page.getByRole('button',{name:'Process sample'})).toHaveCount(6);expect(errors).toEqual([]);
});

test('purchase order retains actual opening allocations',async({page})=>{
 await page.goto('/purchase-orders');await page.getByRole('link',{name:'PO-1002',exact:true}).click();await expect(page.getByRole('heading',{name:'PO-1002',exact:true})).toBeVisible();await expect(page.getByText('$4,000.00',{exact:true})).toBeVisible();
});

test('inline draft resumes, revalidates and approval allocates once',async({page,request})=>{
 await page.goto('/demo');await page.getByRole('button',{name:'Process sample'}).first().click();await expect(page).toHaveURL(/\/runs\//);
 await expect(page.getByText('Ready for approval',{exact:true}).first()).toBeVisible();await page.getByRole('link',{name:'Open invoice',exact:true}).click();
 await expect(page.getByTitle('Original invoice PDF')).toBeVisible();
 await page.getByLabel('Edit Invoice date',{exact:true}).fill('2026-11-11');await page.getByLabel('Review note',{exact:true}).fill('Verified the date against the supplier source.');
 await expect(page.getByText('Review draft saved',{exact:true})).toBeVisible();await page.reload();
 await expect(page.getByLabel('Edit Invoice date',{exact:true})).toHaveValue('2026-11-11');await expect(page.getByLabel('Review note',{exact:true})).toHaveValue('Verified the date against the supplier source.');
 const apply=page.getByRole('button',{name:'Apply corrections & revalidate'});await expect(apply).toBeEnabled();await apply.click();
 await expect(page.getByLabel('Edit Invoice date',{exact:true})).toHaveValue('2026-11-11');
 await page.getByLabel('Review note',{exact:true}).fill('All financial controls and corrected source values verified.');
 const approve=page.getByRole('button',{name:'Approve eligible invoice'});await expect(approve).toBeEnabled();await approve.click();
 await expect(page.getByText(/Approved and rejected invoices are locked/)).toBeVisible();
 const po=await request.get('/api/purchase-orders/PO-1001');expect((await po.json()).remaining_minor).toBe(0);
});

test('emergency non-PO expense requires evidence and separate manager authorization',async({page,request})=>{
 await page.goto('/demo');await page.getByRole('button',{name:'Process sample'}).nth(5).click();await expect(page).toHaveURL(/\/runs\//);await page.getByRole('link',{name:'Open invoice',exact:true}).click();
 await page.getByLabel('Non-PO business justification').fill('Emergency roadside repair was required to restore safe vehicle operation. No existing purchase order applies.');
 await page.getByLabel('Expense reference',{exact:true}).fill('VEH-908 / WO-2026-77');
 await page.getByRole('checkbox',{name:/I reviewed the PO candidates/}).check();
 await page.getByLabel('Supporting evidence PDF').setInputFiles(path.resolve('../data/sample_evidence/repair-work-order.pdf'));
 const submit=page.getByRole('button',{name:'Submit for manager authorization'});await expect(submit).toBeEnabled();await submit.click();
 await expect(page.getByText('Manager authorization required',{exact:true})).toBeVisible();
 await page.getByLabel('Demo role',{exact:true}).selectOption('MANAGER');await page.getByLabel('Review note',{exact:true}).fill('As the demo manager, I verified the work order and authorize exactly USD 1200.');
 const authorize=page.getByRole('button',{name:'Authorize expense as manager'});await expect(authorize).toBeEnabled();await authorize.click();
 await expect(page.getByText('Ready for approval',{exact:true}).first()).toBeVisible();
 await page.screenshot({path:'../docs/screenshots/non-po-authorized.png',fullPage:true});
 await page.getByLabel('Demo role',{exact:true}).selectOption('ANALYST');await page.getByLabel('Review note',{exact:true}).fill('AP independently reviewed all controls and manager authorization.');
 const approve=page.getByRole('button',{name:'Approve eligible invoice'});await expect(approve).toBeEnabled();await approve.click();await expect(page.getByText(/Approved and rejected invoices are locked/)).toBeVisible();
 const id=page.url().split('/').pop();const invoice=await(await request.get('/api/invoices/'+id)).json();expect(invoice.expense_approval.amount_minor).toBe(120000);expect(invoice.po_id).toBeNull();
});

test('queue filters and CSV export reflect actual exceptions',async({page})=>{
 await page.goto('/demo');await page.getByRole('button',{name:'Process sample'}).nth(4).click();await expect(page).toHaveURL(/\/runs\//);await page.getByRole('link',{name:'Open invoice',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Charge outside PO authorization'})).toBeVisible();await page.screenshot({path:'../docs/screenshots/unauthorized-charge.png',fullPage:true});
 await page.getByRole('navigation').getByRole('link',{name:'Invoice queue',exact:true}).click();await page.getByLabel('Search invoices',{exact:true}).fill('PO-1003');await page.getByRole('button',{name:'Apply filters',exact:true}).click();await expect(page.getByRole('link',{name:'INV-2026-003',exact:true})).toBeVisible();
 const event=page.waitForEvent('download');await page.getByRole('button',{name:'Export filtered CSV'}).click();expect((await event).suggestedFilename()).toBe('freightpay-invoices.csv');
});

test('one invalid upload does not stop another PDF in a batch',async({page})=>{
 await page.goto('/process');await page.getByLabel('Invoice PDFs').setInputFiles([{name:'happy.pdf',mimeType:'application/pdf',buffer:readFileSync(path.resolve('../data/sample_invoices/happy-path.pdf'))},{name:'invalid.pdf',mimeType:'application/pdf',buffer:Buffer.from('Not a PDF')}]);
 await page.getByRole('button',{name:'Process All Invoices',exact:true}).click();await expect(page.getByText('The uploaded file is not a PDF',{exact:true})).toBeVisible();await expect(page.getByRole('link',{name:'Inspect execution'})).toBeVisible();
});

test('mobile review navigation fits the viewport',async({page})=>{
 await page.setViewportSize({width:390,height:844});await page.goto('/process');await expect(page.getByRole('heading',{name:'From invoice to informed decision.'})).toBeVisible();expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
});

// Browser contract tests mock Gemini's resulting API responses, never call Gemini.
test('batch selection limit, removal and drag and drop', async ({page}) => {
 await page.goto('/process');
 const file=(i:number)=>({name:`invoice-${i}.pdf`,mimeType:'application/pdf',buffer:Buffer.from('%PDF-test')});
 await page.getByLabel('Invoice PDFs').setInputFiles(Array.from({length:11},(_,i)=>file(i)));
 await expect(page.getByText('Select at most 10 PDFs per batch.')).toBeVisible();
 await page.getByLabel('Invoice PDFs').setInputFiles(Array.from({length:10},(_,i)=>file(i)));
 await expect(page.getByRole('button',{name:/^Remove invoice-/})).toHaveCount(10);
 await page.getByRole('button',{name:'Remove invoice-0.pdf',exact:true}).click();
 await expect(page.getByRole('button',{name:/^Remove invoice-/})).toHaveCount(9);
 const transfer=await page.evaluateHandle(()=>{const d=new DataTransfer();d.items.add(new File(['%PDF-drag'],'dropped.pdf',{type:'application/pdf'}));return d;});
 await page.locator('.dropzone').dispatchEvent('drop',{dataTransfer:transfer});
 await expect(page.getByRole('button',{name:'Remove dropped.pdf'})).toBeVisible();
 await expect(page.getByRole('button',{name:'Process invoice',exact:true})).toBeEnabled();
});

test('batch progress counts every verdict and retries only the failed invoice', async ({page}) => {
 let finish=false, retried=false, batchCalls=0, retryCalls=0;
 await page.route('**/api/invoices/batch',async route=>{
  batchCalls++;
  await route.fulfill({json:{items:[0,1,2,3].map(i=>({submission:{invoice_id:`batch-i-${i}`,run_id:`batch-r-${i}`}}))}});
 });
 await page.route('**/api/runs/batch-r-*',async route=>{
  const id=route.request().url().split('/').pop()!;
  if(id==='retry') {throw new Error('Unexpected retry route');}
  if(route.request().method()==='POST'){
   retryCalls++;retried=true;await route.fulfill({json:{invoice_id:'batch-i-3',run_id:'batch-r-retried'}});return;
  }
  const i=id==='batch-r-retried'?0:Number(id.split('-').pop());
  const status=id==='batch-r-retried'?'COMPLETED':!finish?(i===0?'RUNNING':'PENDING'):i===3?'FAILED':'COMPLETED';
  await route.fulfill({json:{id,invoice_id:`batch-i-${id==='batch-r-retried'?3:i}`,status,stage:'Structured extraction',decision:status==='COMPLETED'?['READY_FOR_APPROVAL','NEEDS_REVIEW','BLOCKED'][i]:null,error:status==='FAILED'?'Gemini rate limited; retry later.':null}});
 });
 // More-specific retry route must be registered last.
 await page.route('**/api/runs/batch-r-3/retry',async route=>{retryCalls++;retried=true;await route.fulfill({json:{invoice_id:'batch-i-3',run_id:'batch-r-retried'}});});
 await page.goto('/process');
 await page.getByLabel('Invoice PDFs').setInputFiles([0,1,2,3].map(i=>({name:`case-${i}.pdf`,mimeType:'application/pdf',buffer:Buffer.from('%PDF-test')})));
 await page.getByRole('button',{name:'Process All Invoices',exact:true}).click();
 await expect(page.getByText('0 of 4 invoices processed.')).toBeVisible();
 await expect(page.locator('.bulk-upload-item .badge').filter({hasText:'Processing'})).toHaveCount(1);
 await expect(page.locator('.bulk-upload-item .badge').filter({hasText:'Pending'})).toHaveCount(3);
 finish=true;
 await expect(page.getByText('4 of 4 invoices processed.')).toBeVisible();
 await expect(page.getByText('Successful (ready for approval): 1 · Review required: 1 · Blocked: 1 · Failed: 1')).toBeVisible();
 await expect(page.getByRole('link',{name:'Open invoice',exact:true})).toHaveCount(4);
 await expect(page.getByRole('progressbar',{name:'Batch progress'})).toHaveAttribute('value','4');
 await page.getByRole('button',{name:'Retry case-3.pdf',exact:true}).click();
 await expect(page.getByText('Successful (ready for approval): 2 · Review required: 1 · Blocked: 1 · Failed: 0')).toBeVisible();
 expect(retried).toBe(true);expect(retryCalls).toBe(1);expect(batchCalls).toBe(1);
 await expect(page.getByRole('button',{name:/^Retry /})).toHaveCount(0);
});

test('linked batch documents are visibly linked to one canonical invoice',async({page})=>{
 await page.route('**/api/invoices/batch',route=>route.fulfill({json:{items:[
  {submission:{invoice_id:'root',run_id:'root-run',disposition:'NEW_SUBMISSION'}},
  {submission:{invoice_id:'alias',run_id:'linked-run',disposition:'NEW_SUBMISSION'}}
 ]}}));
 await page.route('**/api/runs/*',route=>{
  const linked=route.request().url().endsWith('/linked-run');
  return route.fulfill({json:{id:linked?'linked-run':'root-run',invoice_id:'root',status:'COMPLETED',decision:'READY_FOR_APPROVAL',extraction_metadata:linked?{linked_existing_invoice:'root'}:{},result:null,error:null}});
 });
 await page.goto('/process');
 await page.getByLabel('Invoice PDFs').setInputFiles([0,1].map(i=>({name:`same-business-${i}.pdf`,mimeType:'application/pdf',buffer:Buffer.from('%PDF-test')})));
 await page.getByRole('button',{name:'Process All Invoices',exact:true}).click();
 await expect(page.getByText('2 of 2 invoices processed.')).toBeVisible();
 await expect(page.locator('.bulk-upload-item .badge').filter({hasText:'Ready for approval'})).toHaveCount(1);
 await expect(page.locator('.bulk-upload-item .badge').filter({hasText:'Linked'})).toHaveCount(1);
 await expect(page.getByText('Linked to existing invoice; no additional payable obligation.')).toBeVisible();
 await expect(page.getByText(/Successful \(ready for approval\): 1.*Review required: 0.*Blocked: 0.*Failed: 0.*Linked: 1/)).toBeVisible();
 for(const link of await page.getByRole('link',{name:'Open invoice',exact:true}).all()) await expect(link).toHaveAttribute('href','/invoices/root');
});

test('Batch D rejected approval displays current amounts and requires revalidation',async({page,request})=>{
 const upload=async(name:string)=>{
  const response=await request.post('/api/invoices/upload',{multipart:{file:{name,mimeType:'application/pdf',buffer:readFileSync(path.resolve('../data/regression_invoices/'+name))}}});
  expect(response.status()).toBe(202);const submission=await response.json();
  await expect.poll(async()=> (await(await request.get('/api/runs/'+submission.run_id)).json()).status).toBe('COMPLETED');
  return submission;
 };
 const a=await upload('07-valid-partial.pdf'),b=await upload('08-second-partial.pdf');
 await page.goto('/invoices/'+b.invoice_id);
 await page.getByLabel('Review note',{exact:true}).fill('Verified both source and current PO authorization.');
 const approve=page.getByRole('button',{name:'Approve eligible invoice'});await expect(approve).toBeEnabled();
 const first=await request.post('/api/invoices/'+a.invoice_id+'/approve',{data:{reason:'Independently reviewed the first partial invoice'}});expect(first.status()).toBe(200);
 const rejected=page.waitForResponse(r=>r.url().endsWith('/invoices/'+b.invoice_id+'/approve'));
 await approve.click();expect((await rejected).status()).toBe(409);
 await expect(page.getByRole('alert').filter({hasText:'$2,500.00'})).toContainText('$2,000.00');
 await expect(approve).toHaveCount(0);
 await expect(page.getByRole('button',{name:'Revalidate current controls',exact:true})).toBeVisible();
 await page.reload();await expect(approve).toHaveCount(0);
 const po=await(await request.get('/api/purchase-orders/PO-1002')).json();expect(po.remaining_minor).toBe(200000);
 const invoice=await(await request.get('/api/invoices/'+b.invoice_id)).json();expect(invoice.lifecycle).not.toBe('APPROVED');
});
