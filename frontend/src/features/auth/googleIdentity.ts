type IdentityClient = {
  initialize(options: {
    client_id: string;
    nonce: string;
    ux_mode: 'popup';
    callback: (result: { credential: string }) => void;
  }): void;
  renderButton(element: HTMLElement, options: {
    theme: 'outline';
    size: 'large';
    text: 'continue_with';
  }): void;
};

declare global {
  interface Window {
    google?: { accounts: { id: IdentityClient } };
  }
}

let pendingScript: Promise<IdentityClient> | undefined;

export function loadGoogleIdentity(): Promise<IdentityClient> {
  if (window.google?.accounts.id) return Promise.resolve(window.google.accounts.id);
  if (pendingScript) return pendingScript;

  pendingScript = new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = 'https://accounts.google.com/gsi/client';
    script.async = true;
    script.referrerPolicy = 'strict-origin-when-cross-origin';

    function fail() {
      script.remove();
      pendingScript = undefined;
      reject(new Error('Google Identity Services could not load'));
    }

    script.onload = () => {
      if (window.google?.accounts.id) resolve(window.google.accounts.id);
      else fail();
    };
    script.onerror = fail;
    document.head.append(script);
  });

  return pendingScript;
}
