import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { App } from './App';
import { EMPTY_KNOWLEDGE, HEALTH, jsonResponse, KNOWLEDGE } from './test/fixtures';

function stubApi(knowledge = KNOWLEDGE) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      if (url.endsWith('/api/health')) return jsonResponse(200, HEALTH);
      if (url.endsWith('/knowledge')) return jsonResponse(200, knowledge);
      return jsonResponse(404, {});
    }),
  );
}

const rememberJordan = () =>
  localStorage.setItem(
    'holiday-helper:user',
    JSON.stringify({ userId: 'jordan-ab12', name: 'Jordan' }),
  );

describe('App', () => {
  it('takes a new visitor from Welcome to the winter gift list', async () => {
    const user = userEvent.setup();
    stubApi(EMPTY_KNOWLEDGE);
    render(<App />);

    expect(
      await screen.findByRole('heading', { name: 'Who are we shopping for today?' }),
    ).toBeInTheDocument();
    await user.type(screen.getByLabelText('Your first name'), 'Jordan');
    await user.click(screen.getByRole('button', { name: 'Start shopping' }));

    expect(await screen.findByRole('heading', { name: 'Gift lists' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Add your first person' })).toBeInTheDocument();
    expect(JSON.parse(localStorage.getItem('holiday-helper:user')!)).toEqual({
      userId: 'jordan',
      name: 'Jordan',
    });
  });

  it('opens a returning user on their recipient cards and product links', async () => {
    stubApi();
    rememberJordan();
    render(<App />);

    expect(await screen.findByRole('heading', { name: 'Maya' })).toBeInTheDocument();
    expect(screen.getByText('Handmade speckled mug')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /View at Etsy/ })).toHaveAttribute(
      'href',
      'https://www.etsy.com/listing/123456/handmade-speckled-mug',
    );
    expect(screen.getByRole('heading', { name: 'Ask the Holiday Helper' })).toBeInTheDocument();
  });

  it('shows the model and knowledge backend in the health pill', async () => {
    stubApi();
    render(<App />);
    expect(await screen.findByText(/Ergo 1\.0 · Local knowledge · ready/)).toBeInTheDocument();
  });

  it('says how to fix a model the AWS account cannot use yet', async () => {
    const detail = 'Amazon Bedrock is still checking this model.';
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) =>
        url.endsWith('/api/health')
          ? jsonResponse(200, {
              ...HEALTH,
              model_status: { reachable: true, model_ready: false, detail },
            })
          : jsonResponse(404, {}),
      ),
    );
    render(<App />);
    expect(
      await screen.findByText(new RegExp(`Ergo 1\\.0 · Local knowledge · ${detail.slice(0, 40)}`)),
    ).toBeInTheDocument();
  });

  it('opens the setup form from a returning user', async () => {
    const user = userEvent.setup();
    stubApi();
    rememberJordan();
    render(<App />);

    await user.click(await screen.findByRole('button', { name: 'Add or edit people' }));
    expect(screen.getByRole('heading', { name: 'Person 1' })).toBeInTheDocument();
    expect(screen.getByLabelText('Name')).toHaveValue('Maya');
    expect(screen.getByRole('button', { name: 'Save and find gifts' })).toBeInTheDocument();
  });

  it('says the API is offline when the backend does not answer', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => Promise.reject(new TypeError('Failed to fetch'))),
    );
    render(<App />);
    expect(await screen.findByText(/API offline/)).toBeInTheDocument();
  });
});