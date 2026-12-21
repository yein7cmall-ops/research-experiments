`timescale 1ns/1ps
`default_nettype none
// Page-level verification, not serial transport. No physical ports used.
module adapter_tb;
reg clk=0,rst=1,start=0;
reg [7:0] flags;
reg [6:0] idx;
reg [255:0] payload;
wire done;wire [47:0] word;
integer i,j,received=0;
reg [47:0] header;reg [15:0] old_phase;
reg [4095:0] weights,observed;
reg [15:0] stimulus;
always #10 clk=!clk;
learn dut(.clk(clk),.rst(rst),.start(start),.flags(flags),.world(payload),.randoms(32'd0),.flicker(1'b0),.index(idx),.done(done),.result(word));
task automatic issue(input [7:0] op,input [31:0] data,input [6:0] index);
 integer cycles;
 begin
  start=1;idx=index;flags=op;payload=data;@(negedge clk);start=0;cycles=0;
  while(!done && cycles<50000)begin @(negedge clk);cycles=cycles+1;end
  if(done!==1 || (^word)===1'bx)$fatal(1,"response missing, op=%h i=%d",op,idx);
  received=received+1;
 end
endtask
task automatic command(input [7:0] op,input [31:0] data);
 begin
  issue(op,data,0);header=word;
  if(header[47:24]!=={16'h5243,op} || header[2])$fatal(1,"command failed %h %h",op,header);
 end
endtask
task automatic snapshot;
 integer k;
 begin
  command(8'hc3,0);if(header[0]!==1 || header[1]!==0)$fatal(1,"not quiescent");
  issue(8'hc3,0,1);old_phase=word[15:0];
  for(k=0;k<85;k=k+1)begin issue(8'hc3,0,16+k);observed[k*48+:48]=word;end
  issue(8'hc3,0,101);observed[4095:4080]=word[15:0];
  if(word[47:16]!==0)$fatal(1,"padding");
  for(k=0;k<256;k=k+1)if(observed[16*k+:16]!==dut.agent.nn.w[k])$fatal(1,"wrong weight %d",k);
  issue(8'hc3,0,1);if(word[15:0]!==old_phase)$fatal(1,"read advanced phase");
 end
endtask
task automatic edge_in(input [15:0] src,input [15:0] dst);
 begin
  command(8'hc1,{7'd0,1'b0,5'd24,1'b0,src,2'd0});
  if(!header[1] || header[4])$fatal(1,"observation error");
  command(8'hc2,dst);
  if(!header[0] || header[9])$fatal(1,"unexpected observation write");
 end
endtask
integer arm,rc,seed,rev;reg [47:0] status;
initial begin
 if(!$value$plusargs("seed=%h",seed))$fatal(1,"missing seed");
 repeat(4)@(negedge clk);rst=0;repeat(1100)@(negedge clk);
 for(arm=0;arm<4;arm=arm+1)begin
  command(8'hc0,seed);snapshot();if(observed!==0 || old_phase!==seed[15:0])$fatal(1,"bad seed/reset");
  for(i=0;i<6;i=i+1)begin
   command(8'hc1,{7'd0,1'b0,5'd24,1'b0,16'h3333,2'd1});
   if(header[1]!==1 || header[4]!==1)$fatal(1,"no committed move");
   command(8'hc2,header[5]?16'h00f0:16'h000f);
  end
  for(i=0;i<3;i=i+1)begin edge_in(16'h333c,16'h0f00);edge_in(16'hccc3,16'hf000);end
  for(i=0;i<12;i=i+1)begin
   stimulus=i%2==0?16'h333c:16'hccc3;
   command(8'hc1,{7'd0,1'b0,5'd24,(i%4<2),stimulus,2'd2});
   if(header[1] && header[4])command(8'hc2,(i%2==0)?32'h10000:0);
   else if(!header[6])$fatal(1,"missing direct action");
  end
  for(i=0;i<3;i=i+1)begin
   edge_in(16'h000f,(arm%2==0)?16'h0f00:16'hf000);
   edge_in(16'h00f0,(arm%2==0)?16'hf000:16'h0f00);
  end
  snapshot();weights=observed;
  $display("matrix %0d %01024h",arm,weights);
  for(rev=0;rev<2;rev=rev+1)begin
   command(8'hc1,{7'd0,(arm>=2),5'd24,(rev==0),16'h3333,2'd3});status=header;
   if(!status[3] || status[8] || status[9] || status[1])$fatal(1,"invalid test status");
   $display("choice %0d %0d %b %b %b",arm,rev,status[5],status[4],status[7]);
   for(j=1;j<=7;j=j+1)begin issue(8'hc1,0,j);$display("word %0d %012h",j,word);end
   snapshot();if(observed!==weights)$fatal(1,"learning during test");
  end
 end
 $display("PASS adapter panel");$finish;
end
initial begin #120000000;$fatal(1,"timeout");end
endmodule
`default_nettype wire
