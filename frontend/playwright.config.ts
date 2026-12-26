import {defineConfig} from "@playwright/test";
export default defineConfig({
  testDir:"./e2e",
  workers:1,
  use:{baseURL:"http://localhost:3000",channel:process.env.LOCAL_CHROME?"chrome":undefined},
  webServer:{command:"npm run start -- -H 127.0.0.1",url:"http://127.0.0.1:3000/en",reuseExistingServer:!process.env.CI}
});
