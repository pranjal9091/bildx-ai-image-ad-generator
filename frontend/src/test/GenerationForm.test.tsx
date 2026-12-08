import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { GenerationForm } from '@/features/generation/GenerationForm';

describe('GenerationForm Component', () => {
  it('renders all required form inputs and preset controls', () => {
    render(<GenerationForm onSubmit={vi.fn()} isSubmitting={false} />);

    expect(screen.getByLabelText(/Product Image URL/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Product Name/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Product Description/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Target Audience/i)).toBeInTheDocument();
    expect(screen.getByText(/Key Verified Benefits/i)).toBeInTheDocument();
    expect(screen.getByText(/Desired Advertising Tone/i)).toBeInTheDocument();

    // Presets
    expect(screen.getByText(/AeroBottle Titanium/i)).toBeInTheDocument();
    expect(screen.getByText(/Lumina Soy Candle/i)).toBeInTheDocument();

    // Submit button
    expect(
      screen.getByRole('button', { name: /Generate Advertisement/i })
    ).toBeInTheDocument();
  });

  it('populates fields when a sample preset is clicked', async () => {
    render(<GenerationForm onSubmit={vi.fn()} isSubmitting={false} />);

    const sampleButton = screen.getByText(/AeroBottle Titanium/i);
    fireEvent.click(sampleButton);

    expect(screen.getByLabelText(/Product Name/i)).toHaveValue('AeroBottle Titan 750');
    expect(screen.getByLabelText(/Product Image URL/i)).toHaveValue(
      'https://images.unsplash.com/photo-1602143407151-7111542de6e8?w=800&auto=format&fit=crop&q=80'
    );
    expect(screen.getByLabelText(/Product Description/i)).toHaveValue(
      'Ultralight vacuum-insulated titanium hydration flask engineered for alpine mountaineers and endurance cyclists.'
    );
  });

  it('validates required fields before submitting', async () => {
    const handleSubmit = vi.fn();
    render(<GenerationForm onSubmit={handleSubmit} isSubmitting={false} />);

    const submitButton = screen.getByRole('button', { name: /Generate Advertisement/i });
    fireEvent.click(submitButton);

    expect(await screen.findByText(/Product image URL is required/i)).toBeInTheDocument();
    expect(handleSubmit).not.toHaveBeenCalled();
  });

  it('validates description minimum length', async () => {
    const handleSubmit = vi.fn();
    render(<GenerationForm onSubmit={handleSubmit} isSubmitting={false} />);

    fireEvent.change(screen.getByLabelText(/Product Image URL/i), {
      target: { value: 'https://example.com/pic.png' },
    });
    fireEvent.change(screen.getByLabelText(/Product Name/i), {
      target: { value: 'Valid Product' },
    });
    fireEvent.change(screen.getByLabelText(/Product Description/i), {
      target: { value: 'Too short' }, // < 10 chars
    });

    fireEvent.click(screen.getByRole('button', { name: /Generate Advertisement/i }));

    expect(
      await screen.findByText(/Product description must be at least 10 characters/i)
    ).toBeInTheDocument();
    expect(handleSubmit).not.toHaveBeenCalled();
  });

  it('allows adding and removing key benefits', async () => {
    render(<GenerationForm onSubmit={vi.fn()} isSubmitting={false} />);

    const addBtn = screen.getByRole('button', { name: /Add Benefit/i });
    fireEvent.click(addBtn);

    const benefitInputs = screen.getAllByPlaceholderText(/Benefit #/i);
    expect(benefitInputs.length).toBe(2);

    const removeBtns = screen.getAllByLabelText(/Remove benefit/i);
    fireEvent.click(removeBtns[1]);

    const remainingInputs = screen.getAllByPlaceholderText(/Benefit #/i);
    expect(remainingInputs.length).toBe(1);
  });

  it('submits valid form with trimmed payload', async () => {
    const user = userEvent.setup();
    const handleSubmit = vi.fn().mockResolvedValue(undefined);

    render(<GenerationForm onSubmit={handleSubmit} isSubmitting={false} />);

    // Load sample preset for complete valid data
    fireEvent.click(screen.getByText(/AeroBottle Titanium/i));

    const submitBtn = screen.getByRole('button', { name: /Generate Advertisement/i });
    await user.click(submitBtn);

    expect(handleSubmit).toHaveBeenCalledTimes(1);
    const payload = handleSubmit.mock.calls[0][0];
    expect(payload.product_name).toBe('AeroBottle Titan 750');
    expect(payload.key_benefits.length).toBeGreaterThan(0);
    expect(payload.desired_tone).toBe('Minimalist & Clean');
  });

  it('disables submit button and shows loading state while isSubmitting is true', () => {
    render(<GenerationForm onSubmit={vi.fn()} isSubmitting={true} />);

    const submitBtn = screen.getByRole('button', { name: /Submitting Job\.\.\./i });
    expect(submitBtn).toBeDisabled();
  });
});
