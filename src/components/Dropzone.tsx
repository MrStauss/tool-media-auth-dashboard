import { Camera, ClipboardPaste, ImagePlus, Upload } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';

const MAX_CLIENT_BYTES = 10 * 1024 * 1024;

interface DropzoneProps {
  disabled?: boolean;
  onFile: (file: File) => void;
  onReject: (message: string) => void;
}

function isImageFile(file: File): boolean {
  return file.type.startsWith('image/') || /\.(jpe?g|png|webp|gif|tiff?)$/i.test(file.name);
}

export function Dropzone({ disabled, onFile, onReject }: DropzoneProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const cameraRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  const acceptFile = useCallback(
    (file: File | undefined) => {
      if (!file) return;
      if (!isImageFile(file)) {
        onReject('Please choose an image file (JPEG, PNG, WEBP, GIF, or TIFF).');
        return;
      }
      if (file.size > MAX_CLIENT_BYTES) {
        onReject('This file is too large. Upload an image under 10 MB.');
        return;
      }
      onFile(file);
    },
    [onFile, onReject],
  );

  useEffect(() => {
    const onPaste = (event: ClipboardEvent) => {
      if (disabled) return;
      const items = event.clipboardData?.items;
      if (!items) return;
      for (const item of items) {
        if (item.type.startsWith('image/')) {
          const file = item.getAsFile();
          if (file) {
            event.preventDefault();
            acceptFile(file);
            return;
          }
        }
      }
    };
    window.addEventListener('paste', onPaste);
    return () => window.removeEventListener('paste', onPaste);
  }, [acceptFile, disabled]);

  return (
    <section
      className={`rounded-2xl border-2 border-dashed p-5 sm:p-8 transition-colors ${
        dragging ? 'border-sky-500 bg-sky-50' : 'border-slate-300 bg-white'
      } ${disabled ? 'opacity-70' : ''}`}
      onDragEnter={(event) => {
        event.preventDefault();
        if (!disabled) setDragging(true);
      }}
      onDragOver={(event) => {
        event.preventDefault();
        if (!disabled) setDragging(true);
      }}
      onDragLeave={(event) => {
        event.preventDefault();
        if (event.currentTarget.contains(event.relatedTarget as Node)) return;
        setDragging(false);
      }}
      onDrop={(event) => {
        event.preventDefault();
        setDragging(false);
        if (disabled) return;
        acceptFile(event.dataTransfer.files[0]);
      }}
    >
      <div className="flex flex-col items-center text-center gap-4">
        <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-slate-900 text-white">
          <Upload className="h-7 w-7" />
        </div>
        <div className="space-y-2">
          <h2 className="text-xl sm:text-2xl font-semibold text-slate-900">
            Drop an image to check it
          </h2>
          <p className="text-sm sm:text-base text-slate-600 max-w-xl">
            Drag and drop, choose a file, paste with Ctrl+V / Cmd+V, or use your phone camera.
            For personal use on this machine.
          </p>
        </div>

        <div className="flex w-full flex-col gap-3 sm:flex-row sm:justify-center">
          <button
            type="button"
            disabled={disabled}
            onClick={() => inputRef.current?.click()}
            className="inline-flex min-h-12 items-center justify-center gap-2 rounded-xl bg-slate-900 px-4 py-3 text-sm font-medium text-white hover:bg-slate-800 disabled:cursor-not-allowed"
          >
            <ImagePlus className="h-4 w-4" />
            Choose image
          </button>
          <button
            type="button"
            disabled={disabled}
            onClick={() => cameraRef.current?.click()}
            className="inline-flex min-h-12 items-center justify-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm font-medium text-slate-800 hover:bg-slate-50 disabled:cursor-not-allowed"
          >
            <Camera className="h-4 w-4" />
            Take photo
          </button>
        </div>

        <p className="flex items-center gap-2 text-xs sm:text-sm text-slate-500">
          <ClipboardPaste className="h-4 w-4 shrink-0" />
          Clipboard paste works anywhere on this page.
        </p>

        <p className="max-w-xl rounded-xl bg-slate-50 px-4 py-3 text-left text-xs sm:text-sm leading-relaxed text-slate-600">
          Privacy: uploaded media is analyzed in memory and discarded immediately after
          processing. A local cache may keep hashes and verdict metadata, never the raw image.
        </p>
      </div>

      <input
        ref={inputRef}
        type="file"
        accept="image/*"
        className="hidden"
        onChange={(event) => {
          acceptFile(event.target.files?.[0]);
          event.target.value = '';
        }}
      />
      <input
        ref={cameraRef}
        type="file"
        accept="image/*"
        capture="environment"
        className="hidden"
        onChange={(event) => {
          acceptFile(event.target.files?.[0]);
          event.target.value = '';
        }}
      />
    </section>
  );
}
