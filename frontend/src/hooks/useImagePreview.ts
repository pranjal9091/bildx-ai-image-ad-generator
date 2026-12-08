import { useEffect, useState } from 'react';

export type ImagePreviewStatus = 'idle' | 'loading' | 'success' | 'error';

export interface ImagePreviewState {
  status: ImagePreviewStatus;
  url: string | null;
  error: string | null;
  dimensions: { width: number; height: number } | null;
}

export function useImagePreview(imageUrl: string): ImagePreviewState {
  const [state, setState] = useState<ImagePreviewState>({
    status: 'idle',
    url: null,
    error: null,
    dimensions: null,
  });

  useEffect(() => {
    const trimmed = imageUrl.trim();

    if (!trimmed) {
      setState({
        status: 'idle',
        url: null,
        error: null,
        dimensions: null,
      });
      return;
    }

    // Basic URL validation
    try {
      const parsed = new URL(trimmed);
      if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
        setState({
          status: 'error',
          url: null,
          error: 'Only HTTP and HTTPS image URLs are supported.',
          dimensions: null,
        });
        return;
      }
    } catch {
      setState({
        status: 'error',
        url: null,
        error: 'Please enter a valid HTTP/HTTPS URL.',
        dimensions: null,
      });
      return;
    }

    setState({
      status: 'loading',
      url: trimmed,
      error: null,
      dimensions: null,
    });

    let isMounted = true;
    const img = new Image();

    img.onload = () => {
      if (!isMounted) return;
      setState({
        status: 'success',
        url: trimmed,
        error: null,
        dimensions: {
          width: img.naturalWidth,
          height: img.naturalHeight,
        },
      });
    };

    img.onerror = () => {
      if (!isMounted) return;
      setState({
        status: 'error',
        url: trimmed,
        error: 'Unable to load image from URL. Ensure the image is public and CORS-accessible.',
        dimensions: null,
      });
    };

    img.src = trimmed;

    return () => {
      isMounted = false;
      img.onload = null;
      img.onerror = null;
    };
  }, [imageUrl]);

  return state;
}
