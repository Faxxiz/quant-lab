export type HealthResponse = {
  status: 'ok'
  service: 'quant-lab-api'
}

export async function fetchHealth(
  signal?: AbortSignal,
): Promise<HealthResponse> {
  let response: Response

  try {
    response = await fetch('/api/health', { signal })
  } catch (error) {
    if (error instanceof Error && error.name === 'AbortError') {
      throw error
    }
    throw new Error(
      'Could not reach the backend API. Check that it is running.',
      { cause: error },
    )
  }

  if (!response.ok) {
    throw new Error(`Backend API returned HTTP ${response.status}.`)
  }

  let data: unknown
  try {
    data = await response.json()
  } catch {
    throw new Error('Backend API returned an invalid response.')
  }

  if (
    typeof data !== 'object' ||
    data === null ||
    !('status' in data) ||
    data.status !== 'ok' ||
    !('service' in data) ||
    data.service !== 'quant-lab-api'
  ) {
    throw new Error('Backend API returned an unexpected health response.')
  }

  return { status: 'ok', service: 'quant-lab-api' }
}
