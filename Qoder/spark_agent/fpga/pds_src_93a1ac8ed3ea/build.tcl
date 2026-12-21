set here [file dirname [file normalize [info script]]]
add_design [file join $here spark_top.v]
add_constraint [file join $here spark_top.fdc]
# Da Vinci Pro Logos2 board guide v1.0 pp.81,190: PG2L200H-6IFBB484.
# Confirm actual board marking before any user-authorized SRAM test. Not for 676.
set_arch -family Logos2 -device PG2L200H -speedgrade -6 -package FBB484
# PG2L200H rejects -top_module on synthesize, but accepts it during compile.
compile -top_module spark_top
synthesize -ads -selected_syn_tool_opt 2
dev_map
pnr
report_timing
gen_bit_stream
puts "SPARK_FLOW_FINISHED"
