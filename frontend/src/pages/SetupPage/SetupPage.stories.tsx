import type { Meta, StoryObj } from '@storybook/react-vite'
import SetupPage from '@/pages/SetupPage/SetupPage'
import type { SetupBridge, SetupState, SetupStepStatus } from '@/types'

const LABELS = ['PCの確認', 'Python 環境の準備', 'モデルのダウンロード', '起動'] as const
const IDS = ['check', 'python', 'models', 'launch'] as const

function state(
  statuses: SetupStepStatus[],
  overrides: Partial<SetupState> = {},
  running: { percent?: number | null; message?: string } = {},
): SetupState {
  return {
    steps: IDS.map((id, index) => {
      const status = statuses[index] ?? 'pending'
      return {
        id,
        label: LABELS[index],
        status,
        percent: status === 'running' ? (running.percent ?? null) : null,
        message:
          status === 'running'
            ? (running.message ?? '')
            : index === 0 && status === 'done'
              ? 'darwin arm64、メモリ 24.0GB、空き容量 180.5GB、Apple Silicon（24.0GB）'
              : '',
      }
    }),
    warnings: [],
    error: null,
    logFile: '/Users/you/Library/Logs/ehon-studio-desktop/setup.log',
    finished: false,
    ...overrides,
  }
}

// A setup that stays in one state; もう一度 does nothing.
function fixed(value: SetupState): SetupBridge {
  return {
    getState: async () => value,
    onState: () => () => undefined,
    retry: () => undefined,
  }
}

// The download goes up by a few percent each half second.
function downloading(): SetupBridge {
  return {
    getState: async () => state(['done', 'done', 'running'], {}, { percent: 0, message: '文章のモデル（1/2）' }),
    onState: (listener) => {
      let percent = 0
      const timer = setInterval(() => {
        percent = (percent + 3) % 100
        listener(state(['done', 'done', 'running'], {}, { percent, message: '文章のモデル（1/2）' }))
      }, 500)
      return () => clearInterval(timer)
    },
    retry: () => undefined,
  }
}

const meta = {
  title: '画面/SetupPage',
  component: SetupPage,
} satisfies Meta<typeof SetupPage>

export default meta

type Story = StoryObj<typeof meta>

export const Python: Story = {
  args: { setup: fixed(state(['done', 'running'], {}, { message: 'Downloading torch (70.4MiB)' })) },
}

export const Downloading: Story = {
  args: { setup: downloading() },
}

export const SmallMemory: Story = {
  args: {
    setup: fixed(
      state(['done', 'running'], {
        warnings: ['メモリが 8.0GB で、16GB より少ないです。生成が遅くなったり、途中で止まったりすることがあります。'],
      }),
    ),
  },
}

export const NotEnoughDisk: Story = {
  args: {
    setup: fixed(
      state(['failed'], { error: '空き容量が足りません。いまの空き容量は 12.3GB で、40GB 以上が必要です。' }),
    ),
  },
}

export const DownloadFailed: Story = {
  args: {
    setup: fixed(state(['done', 'done', 'failed'], { error: 'モデルのダウンロードで止まりました。connection reset' })),
  },
}

export const Finished: Story = {
  args: { setup: fixed(state(['done', 'done', 'done', 'done'], { finished: true })) },
}
