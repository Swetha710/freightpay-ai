import {defineConfig} from '@playwright/test';
const windows=process.platform==='win32';
const port=process.env.PLAYWRIGHT_PORT||'8011';
const python=windows?'..\\.venv\\Scripts\\python.exe':'../.venv/bin/python';
export default defineConfig({testDir:'./tests',fullyParallel:false,workers:1,timeout:45000,use:{baseURL:`http://127.0.0.1:${port}`,headless:true,channel:process.env.PLAYWRIGHT_BROWSER_CHANNEL||(windows?'msedge':'chromium'),screenshot:'only-on-failure'},webServer:{command:`${python} -m uvicorn ui_test_app:app --app-dir ../backend/tests --host 127.0.0.1 --port ${port}`,url:`http://127.0.0.1:${port}/api/health`,reuseExistingServer:false,timeout:60000,env:{DATABASE_URL:`sqlite:///../storage/ui-smoke-${Date.now()}.db`,STORAGE_DIR:'../storage/ui-smoke',GEMINI_API_KEY:'',ACCESS_TOKEN:'',DEMO_RESET_ENABLED:'false',FREIGHTPAY_BROWSER_TEST:'1'}}});
