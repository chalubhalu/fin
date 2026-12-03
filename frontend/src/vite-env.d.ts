interface ImportMetaEnv {
  readonly VITE_DEMO_MODE?: string;
  readonly PROD?: boolean;
  readonly BASE_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
