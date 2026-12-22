import { Camera, ClipboardPaste, ImagePlus, Link as LinkIcon, Upload, Video } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { isHttpUrl } from '../services/api';

const MAX_IMAGE_BYTES = 10 * 1024 * 1024;
const MAX_VIDEO_BYTES = 50 * 1024 * 1024;

interface DropzoneProps {
  disabled?: boolean;
  urlValue: string;
  onUrlChange: (value: string) => void;
  onFile: (file: File, sourceType?: 'upload' | 'paste') => void;
  onUrl: (url: string) => void;
  onReject: (message: string) => void;
}

function isImageFile(file: File): boolean {
  return file.type.startsWith('image/') || /\.(jpe?g|png|webp|gif|tiff?)$/i.test(file.name);
}

function isVideoFile(file: File): boolean {
  return file.type.startsWith('video/') || /\.(mp4|mov|webm|m4v)$/i.test(file.name);
}

export function Dropzone({ disabled, urlValue, onUrlChange, onFile, onUrl, onReject }: DropzoneProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const cameraRef = useRef<HTMLInputElement>(null);
  const videoRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  const acceptFile = useCallback(
    (file: File | undefined, sourceType: 'upload' | 'paste' = 'upload') => {
      if (!file) return;
      if (!isImageFile(file) && !isVideoFile(file)) {
        onReject('Please choose an image or video file (JPEG, PNG, WEBP, GIF, TIFF, MP4, MOV, WEBM, or M4V).');
        return;
      }
      const limit = isVideoFile(file) ? MAX_VIDEO_BYTES : MAX_IMAGE_BYTES;
      if (file.size > limit) {
        onReject(
          isVideoFile(file)
            ? 'This video is too large. Upload a video under 50 MB.'
            : 'This file is too large. Upload an image under 10 MB.',
        );
        return;
      }
      onFile(file, sourceType);
    },
    [onFile, onReject],
  );

  useEffect(() => {
    const onPaste = (event: ClipboardEvent) => {
      if (disabled) return;
      const items = event.clipboardData?.items;
      if (items) {
        for (const item of items) {
          if (item.type.startsWith('image/')) {
            const file = item.getAsFile();
            if (file) {
              event.preventDefault();
              acceptFile(file, 'paste');
              return;
            }
          }
        }
      }
      const text = event.clipboardData?.getData('text')?.trim() || '';
      if (text && isHttpUrl(text)) {
        event.preventDefault();
        onUrlChange(text);
        onUrl(text);
      }
    };
    window.addEventListener('paste', onPaste);
    return () => window.removeEventListener('paste', onPaste);
  }, [acceptFile, disabled, onUrl, onUrlChange]);

  return (
    <section className="space-y-4">
      <div
        className={`rounded-2xl border-2 border-dashed p-4 sm:p-8 transition-colors ${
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
              Check a photo, video, paste, or link
            </h2>
            <p className="text-sm sm:text-base text-slate-600 max-w-xl">
              Drag and drop, choose a file, paste an image or URL, or use your phone camera.
            </p>
            <p className="text-xs sm:text-sm text-amber-800 bg-amber-50 rounded-xl px-3 py-2">
              Use the original file rather than a screenshot — screenshots strip C2PA and EXIF metadata.
            </p>
          </div>

          <div className="grid w-full grid-cols-1 gap-3 sm:grid-cols-3">
            <button
              type="button"
              disabled={disabled}
              onClick={() => inputRef.current?.click()}
              className="inline-flex min-h-12 items-center justify-center gap-2 rounded-xl bg-slate-900 px-4 py-3 text-sm font-medium text-white hover:bg-slate-800 disabled:cursor-not-allowed"
            >
              <ImagePlus className="h-4 w-4" />
              Choose photo
            </button>
            <button
              type="button"
              disabled={disabled}
              onClick={() => videoRef.current?.click()}
              className="inline-flex min-h-12 items-center justify-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm font-medium text-slate-800 hover:bg-slate-50 disabled:cursor-not-allowed"
            >
              <Video className="h-4 w-4" />
              Choose video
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
            Paste an image or an http(s) link anywhere on this page.
          </p>

          <p className="max-w-xl rounded-xl bg-slate-50 px-4 py-3 text-left text-xs sm:text-sm leading-relaxed text-slate-600">
            Privacy: uploaded media is analyzed in memory and discarded immediately after
            processing. History keeps hashes and verdict metadata, never the raw file.
          </p>
        </div>

        <input
          ref={inputRef}
          type="file"
          accept="image/*,.jpg,.jpeg,.png,.webp,.gif,.tif,.tiff"
          className="hidden"
          onChange={(event) => {
            acceptFile(event.target.files?.[0]);
            event.target.value = '';
          }}
        />
        <input
          ref={videoRef}
          type="file"
          accept="video/mp4,video/quicktime,video/webm,video/x-m4v,.mp4,.mov,.webm,.m4v"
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
      </div>

      <form
        className="rounded-2xl border border-slate-200 bg-white p-4 sm:p-5"
        onSubmit={(event) => {
          event.preventDefault();
          const next = urlValue.trim();
          if (!isHttpUrl(next)) {
            onReject('Paste a direct http:// or https:// image or video link.');
            return;
          }
          onUrl(next);
        }}
      >
        <label htmlFor="media-url" className="text-sm font-medium text-slate-800">
          Check a direct media link
        </label>
        <div className="mt-3 flex flex-col gap-3 sm:flex-row">
          <div className="relative min-w-0 flex-1">
            <LinkIcon className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              id="media-url"
              type="url"
              inputMode="url"
              autoCapitalize="off"
              autoCorrect="off"
              placeholder="https://example.com/original.jpg"
              value={urlValue}
              disabled={disabled}
              onChange={(event) => onUrlChange(event.target.value)}
              className="min-h-12 w-full rounded-xl border border-slate-300 bg-white py-3 pl-10 pr-3 text-sm text-slate-900 outline-none focus:border-slate-500"
            />
          </div>
          <button
            type="submit"
            disabled={disabled}
            className="inline-flex min-h-12 items-center justify-center rounded-xl bg-slate-900 px-4 py-3 text-sm font-medium text-white hover:bg-slate-800 disabled:cursor-not-allowed"
          >
            Check link
          </button>
        </div>
      </form>
    </section>
  );
}
