import { mkdir, cp } from 'node:fs/promises';
await mkdir('dist', {recursive:true});
await cp('web', 'dist', {recursive:true});
console.log('Static frontend built. Python backend must be hosted separately.');
