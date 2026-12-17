import type { StorybookConfig } from '@storybook/react-vite'

const config: StorybookConfig = {
  stories: ['../src/**/*.stories.@(ts|tsx)'],
  framework: '@storybook/react-vite',
  core: {
    disableTelemetry: true,
  },
  // The pictures of the stories, at the addresses bookFileUrl and sampleFileUrl give for the book "book".
  staticDirs: [
    { from: './files', to: '/books/book/files' },
    { from: './files', to: '/samples/book' },
  ],
  // Without a server, the files come from Storybook itself: an empty API_BASE makes the addresses relative.
  viteFinal: (viteConfig) => ({
    ...viteConfig,
    define: { ...viteConfig.define, 'import.meta.env.VITE_API_BASE': JSON.stringify('') },
  }),
}

export default config
