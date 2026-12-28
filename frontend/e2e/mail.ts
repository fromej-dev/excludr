import { existsSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, type APIRequestContext } from '@playwright/test'

/** The file the test server writes emails to (EMAIL_DEV_OUTBOX in the Playwright configs). */
const OUTBOX = fileURLToPath(new URL('../../e2e_outbox.jsonl', import.meta.url))

function codesTo(email: string): string[] {
  if (!existsSync(OUTBOX)) return []
  return readFileSync(OUTBOX, 'utf8')
    .split('\n')
    .slice(0, -1) // the last line is empty or still being written
    .map((line) => JSON.parse(line) as { to: string; text: string })
    .filter((mail) => mail.to === email)
    .map((mail) => mail.text.match(/\b\d{6}\b/)?.[0] ?? '')
}

/** Run `send` and return the code of the email it causes. */
export async function requestCode(email: string, send: () => Promise<unknown>): Promise<string> {
  const before = codesTo(email).length
  await send()
  await expect.poll(() => codesTo(email).length, { intervals: [50, 100, 250] }).toBeGreaterThan(before)
  return codesTo(email).pop()!
}

/** Create an account through the API and return its access token. */
export async function signUp(request: APIRequestContext, email: string, name: string): Promise<string> {
  let challenge_id = ''
  const code = await requestCode(email, async () => {
    const res = await request.post('/api/v1/auth/register', { data: { email, name } })
    expect(res.status()).toBe(202)
    challenge_id = (await res.json()).challenge_id
  })
  const res = await request.post('/api/v1/auth/token', { data: { challenge_id, code } })
  expect(res.status()).toBe(200)
  return (await res.json()).access_token
}
