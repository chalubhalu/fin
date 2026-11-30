import { build } from 'vite';
import viteConfig from '../vite.config.mjs';

await build({
  ...viteConfig,
  configFile: false,
});
