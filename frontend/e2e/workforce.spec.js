import {test,expect} from '@playwright/test';
test('real application login, incident, approval and trace',async({page})=>{
 test.setTimeout(360000);
 const engineer=process.env.SRE_ENGINEER_TOKEN,approver=process.env.SRE_APPROVER_TOKEN;
 expect(engineer,'Engineer token required').toBeTruthy(); expect(approver,'Approver token required').toBeTruthy();
 await page.goto(process.env.SRE_URL||'http://localhost:8080');
 await page.getByLabel('Access token').fill(engineer);await page.getByRole('button',{name:'Connect'}).click();
 await page.getByLabel('Simulation').selectOption('deploy-regression');
 const submitted=page.waitForResponse(r=>r.url().endsWith('/api/incidents')&&r.request().method()==='POST');
 await page.getByRole('button',{name:'Run investigation'}).click();
 const response=await submitted;expect(response.status()).toBe(202);const {id}=await response.json();
 await expect(page.getByText('Independent approval required')).toBeVisible({timeout:240000});
 await expect(page.getByText('Execution timeline')).toBeVisible();
 await page.getByRole('button',{name:'Switch identity'}).click();await page.getByLabel('Access token').fill(approver);await page.getByRole('button',{name:'Connect'}).click();
 await page.getByTestId('incident-'+id).click();
 await page.getByRole('button',{name:'Approve simulated action'}).click();
 await expect(page.getByText('Simulation verified healthy.')).toBeVisible({timeout:60000});
 await expect(page.getByText('workflow.simulated_remediation',{exact:true})).toBeVisible();
});
