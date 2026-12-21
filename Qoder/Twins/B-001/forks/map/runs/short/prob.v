`timescale 1ns/1ps
`default_nettype none
// Simulator of two outlets on the same FPGA. Only the selected resource is
// connected to the learner, after the motor register has been committed.
module outlet(input wire [7:0] wiring,input wire changed,input wire [1:0] cue,
              input wire action, output wire resource);
 wire [3:0] route=wiring[3:0]^(changed?wiring[7:4]:4'b0);
 assign resource=action^route[cue];
endmodule
`default_nettype wire
