"use client";

import React, { useRef, useState } from "react";

export interface MediaDropzoneProps {
  urls: string[];
  onChange: (nextUrls: string[]) => void;
  onUpload: (files: File[]) => Promise<string[]>;
  accept?: string;
  multiple?: boolean;
  uploadLabel?: string;
  hint?: string;
  className?: string;
}

export function MediaDropzone({
  urls,
  onChange,
  onUpload,
  accept = "image/*",
  multiple = true,
  uploadLabel = "Add images",
  hint = "Accepts images",
  className = "",
}: MediaDropzoneProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [isUploading, setIsUploading] = useState(false);

  async function handleFiles(files: FileList | null) {
    if (!files || files.length === 0) return;
    setIsUploading(true);
    try {
      const uploaded = await onUpload(Array.from(files));
      if (uploaded.length > 0) {
        onChange(multiple ? [...urls, ...uploaded] : [uploaded[0]]);
      }
    } finally {
      setIsUploading(false);
      if (inputRef.current) inputRef.current.value = "";
    }
  }

  return (
    <div className={`flex flex-col gap-2.5 ${className}`.trim()}>
      {urls.length > 0 ? (
        <div className="grid grid-cols-[repeat(auto-fill,minmax(76px,1fr))] gap-2">
          {urls.map((src, idx) => (
            <div
              key={`${src}-${idx}`}
              className="relative aspect-square overflow-hidden rounded-lg border border-black/8 bg-[#f7f7f7]"
            >
              <img
                src={src}
                alt={`Uploaded media ${idx + 1}`}
                className="block h-full w-full object-cover"
              />
              <button
                type="button"
                className="absolute top-1 right-1 h-5 w-5 cursor-pointer rounded-full border-0 bg-[#101010]/80 text-[13px] leading-none text-white"
                aria-label={`Remove image ${idx + 1}`}
                onClick={() => onChange(urls.filter((_, i) => i !== idx))}
              >
                ×
              </button>
            </div>
          ))}
        </div>
      ) : null}

      <button
        type="button"
        className="flex w-full cursor-pointer flex-col items-center gap-1 rounded-[10px] border border-dashed border-black/15 bg-[#f7f7f7] px-3 py-[18px] hover:bg-[#f2f2f2]"
        disabled={isUploading}
        onClick={() => inputRef.current?.click()}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          void handleFiles(e.dataTransfer.files);
        }}
      >
        <span className="text-[13px] font-medium text-[#101010]">
          {isUploading ? "Uploading..." : uploadLabel}
        </span>
        <span className="text-xs text-[#616161]">{hint}</span>
      </button>

      <input
        ref={inputRef}
        type="file"
        accept={accept}
        multiple={multiple}
        className="hidden"
        onChange={(e) => void handleFiles(e.target.files)}
      />
    </div>
  );
}
