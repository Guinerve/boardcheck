# SLD drawing conventions for `boardcheck sld`

boardcheck reads DXF entities, not images. A drawing must follow these
conventions. `boardcheck demo-dxf out.dxf` writes a drawing that does.

## Entities

| What | DXF entity | Layer or block |
|---|---|---|
| Busbar | LINE or LWPOLYLINE. One entity is one bus. | layer `SLD_BUS` |
| Bus name and voltage | INSERT of block `SLD_BUSTAG`, insertion point on the bus | attributes `ID`, `KV`, `DESC`, `FAULT_STUDY` (`no` excludes the bus from the Faultline fault sweep) |
| Connection | LINE or LWPOLYLINE; its two end points connect | layer `SLD_WIRE` |
| Breaker | INSERT of `SLD_CB` | two terminals |
| Fuse | INSERT of `SLD_FUSE` | two terminals |
| Transformer | INSERT of `SLD_TX` | two terminals, HV first |
| Cable | INSERT of `SLD_CABLE` | two terminals |
| Grid supply | INSERT of `SLD_GRID` | one terminal |
| Generator | INSERT of `SLD_GEN` | one terminal |
| Load | INSERT of `SLD_LOAD` | one terminal |

Terminals are POINT entities on layer `PIN` inside each block definition. For
a two-terminal block, the pin with the larger block-local y is the upstream
(`from`) terminal. Inserts may be rotated, scaled or mirrored; boardcheck
applies the insert transform to the pins.

Two things connect when a terminal or wire end lies within the snap tolerance
(`--tol`, default 0.5 drawing units) of another terminal, another wire end, or
any segment of a bus. A connected set that contains no bus becomes an implicit
junction (`J1`, `J2`, ...).

## Attributes

| Block | Attributes |
|---|---|
| `SLD_CB` | `TAG`; `KIND` = `acb`, `mccb`, `mcb` or `fuse`; for acb/mccb: `IN_A`, `IR_A`, `TR_S`, optional `ISD_X`, `TSD_S`, `II_X`, `IG_X`, `TG_S`, `SD_I2T`, `GROUP`; for mcb: `RATING_A`, `CURVE` |
| `SLD_FUSE` | `TAG`, `RATING_A` |
| `SLD_TX` | `TAG`, `SN_KVA`, `UK_PCT`, `XR`, `VECTOR`, optional `HV_KV`, `LV_KV` |
| `SLD_CABLE` | `TAG`, `LENGTH_M`, `R1`, `X1`, `R0`, `X0` (ohm/km), optional `PARALLEL` |
| `SLD_GRID` | `TAG`, `KV`, `SK_MVA`, optional `SK_MIN_MVA`, `XR`, `Z0Z1` (`null` for no zero-sequence path) |
| `SLD_GEN` | `TAG`, `KV`, `SN_KVA`, `XD_PP`, optional `XR` |
| `SLD_LOAD` | `TAG`, optional `KW` |

Empty attributes count as missing. boardcheck does not invent a missing value:
the Faultline export stops with an error that names the tag and attribute.

## Faultline export

* Buses: every drawn bus, plus every implicit junction that is not removed below.
* A breaker or fuse that meets exactly one cable or transformer at an implicit
  junction is placed on that branch, at the end nearest the breaker. The
  junction disappears. This gives the usual Faultline form (ACB on the
  transformer's LV end, MCCB at the from end of its cable).
* Any other breaker or fuse becomes a `switch` branch carrying the device.
* One mode, `normal`, with every source in service and the first setting group.
* `schema_version` is `"0.1"` for a radial network and `"0.2"` when the graph has a loop.
* Buses that carry a source and no load get `has_load: false`; junctions too.

The device schedule (`--schedule out.csv`) lists every element with its tag,
kind, block, from and to nodes, insertion point and attributes. Attribute
names that clash with a column name get an `attr_` prefix (for example
`attr_kind`).

## Limits

* No raster or PDF input. No symbol recognition.
* Wires connect only at their end points. A wire that crosses another wire
  without an end point there does not connect to it.
* Text that is not a block attribute is ignored.
* Busbar sections joined directly by a wire are merged into one bus with a warning.
