# Code and data notices

The FreeInkType CLI and its documentation are available under the
[MIT License](LICENSE). The following notices cover the included components
and the data used for training.

* The CrossPoint runtime, projection fitter and family pack tools derive from
  FreeInk's MIT-licensed implementation. See the
  [MIT license](src/freeinktype/crosspoint/common/LICENSE) and
  [source material notes](src/freeinktype/crosspoint/common/NOTICE.md).
* The PebbleOS decoder sources carry their own Apache 2.0 file headers.
  The [Apache license](src/freeinktype/pebble/runtime/LICENSE) travels with them.
* The pretrained reader data derives from several sources. The family and
  script notices are included under `crosspoint/common/licenses` and copied
  into each exported library. Keep the notices with any redistributed model.
* You supply the watch resources, translation packs and training fonts.
  Confirm the terms of those inputs before sharing a model or a build.
  Training outputs include host-side copies of the reference pixels and
  text used for verification. Keep them private.
