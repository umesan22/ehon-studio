import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import SetupPage from '@/pages/SetupPage/SetupPage'
import type { SetupBridge, SetupState, SetupStepStatus } from '@/types'

afterEach(() => {
  cleanup()
})

const LABELS = ['PCの確認', 'Python 環境の準備', 'モデルのダウンロード', '起動'] as const
const IDS = ['check', 'python', 'models', 'launch'] as const

function state(
  statuses: SetupStepStatus[],
  overrides: Partial<SetupState> = {},
  step: { percent?: number | null; message?: string } = {},
): SetupState {
  return {
    steps: IDS.map((id, index) => {
      const status = statuses[index] ?? 'pending'
      return {
        id,
        label: LABELS[index],
        status,
        percent: status === 'running' ? (step.percent ?? null) : null,
        message: status === 'running' ? (step.message ?? '') : '',
      }
    }),
    warnings: [],
    error: null,
    logFile: '/logs/setup.log',
    finished: false,
    ...overrides,
  }
}

function bridge(initial: SetupState | null): SetupBridge & { send: (s: SetupState) => void } {
  let listener: ((s: SetupState) => void) | null = null
  return {
    getState: vi.fn<SetupBridge['getState']>(async () => initial),
    onState: vi.fn<SetupBridge['onState']>((l) => {
      listener = l
      return () => {
        listener = null
      }
    }),
    retry: vi.fn<SetupBridge['retry']>(),
    send: (s) => act(() => listener?.(s)),
  }
}

function steps(): HTMLElement[] {
  return within(screen.getByRole('list', { name: '準備の手順' })).getAllByRole('listitem')
}

describe('SetupPage', () => {
  it('shows the four steps and the state of each', async () => {
    render(<SetupPage setup={bridge(state(['done', 'running']))} />)

    expect(await screen.findByRole('list', { name: '準備の手順' })).toBeDefined()
    expect(steps().map((item) => item.textContent)).toEqual([
      'PCの確認できました',
      'Python 環境の準備進めています',
      'モデルのダウンロード待機中',
      '起動待機中',
    ])
  })

  it('shows the download percent as it comes', async () => {
    const setup = bridge(state(['done', 'done', 'running'], {}, { percent: 0, message: '絵のモデル（1/2）' }))
    render(<SetupPage setup={setup} />)
    await screen.findByRole('list', { name: '準備の手順' })

    setup.send(state(['done', 'done', 'running'], {}, { percent: 42, message: '絵のモデル（1/2）' }))

    expect(screen.getByText('進めています 42%')).toBeDefined()
    expect(screen.getByText('絵のモデル（1/2）')).toBeDefined()
    const bar = screen.getByRole('progressbar', { name: 'モデルのダウンロード' })
    expect(bar.getAttribute('value')).toBe('42')
  })

  it('shows a bar without a value while a step has no percent', async () => {
    render(<SetupPage setup={bridge(state(['done', 'running'], {}, { message: 'Installed 70 packages' }))} />)

    const bar = await screen.findByRole('progressbar', { name: 'Python 環境の準備' })
    expect(bar.hasAttribute('value')).toBe(false)
    expect(screen.getByText('Installed 70 packages')).toBeDefined()
  })

  it('shows the warnings', async () => {
    const warning = 'メモリが 8.0GB で、16GB より少ないです。'
    render(<SetupPage setup={bridge(state(['done', 'running'], { warnings: [warning] }))} />)

    const list = await screen.findByRole('list', { name: '注意' })
    expect(list.textContent).toBe(warning)
  })

  it('shows why it stopped and tries again', async () => {
    const error = '空き容量が足りません。いまの空き容量は 12.0GB で、40GB 以上が必要です。'
    const setup = bridge(state(['failed'], { error }))
    render(<SetupPage setup={setup} />)

    expect((await screen.findByRole('alert')).textContent).toBe(error)
    expect(screen.getByText('くわしい記録: /logs/setup.log')).toBeDefined()
    const button = screen.getByRole('button', { name: 'もう一度' })
    fireEvent.click(button)

    expect(setup.retry).toHaveBeenCalledTimes(1)
    expect(button).toHaveProperty('disabled', true)

    // The setup starts again from the failed step.
    setup.send(state(['running']))
    expect(screen.queryByRole('alert')).toBeNull()
    expect(steps()[0]?.textContent).toBe('PCの確認進めています')
  })

  it('says when it is finished', async () => {
    render(<SetupPage setup={bridge(state(['done', 'done', 'done', 'done'], { finished: true }))} />)

    expect(await screen.findByText('準備ができました。画面を開いています')).toBeDefined()
  })

  it('keeps a state sent before the first one arrives', async () => {
    let resolve: (s: SetupState | null) => void = () => undefined
    const setup = bridge(null)
    setup.getState = () => new Promise((r) => (resolve = r))
    render(<SetupPage setup={setup} />)

    setup.send(state(['done', 'running']))
    await act(async () => resolve(state(['running'])))

    expect(steps()[0]?.textContent).toBe('PCの確認できました')
  })

  it('stops listening when it is closed', async () => {
    const setup = bridge(state(['running']))
    const stop = vi.fn<() => void>()
    setup.onState = vi.fn<SetupBridge['onState']>(() => stop)
    const { unmount } = render(<SetupPage setup={setup} />)
    await screen.findByRole('list', { name: '準備の手順' })

    unmount()

    expect(stop).toHaveBeenCalledTimes(1)
  })
})
